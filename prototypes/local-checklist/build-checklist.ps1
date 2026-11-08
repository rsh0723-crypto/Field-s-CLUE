[CmdletBinding()]
param(
    [string]$ForecastPath = "",
    [switch]$SelfTest,
    [switch]$Replay
)
$ErrorActionPreference = "Stop"

function Convert-ToPlainText([string]$Text) {
    $plain = $Text -replace '(?i)<br\s*/?>', "`n"
    $plain = $plain -replace '<[^>]+>', ''
    return [Net.WebUtility]::HtmlDecode($plain).Trim()
}

function New-FarmChecklist {
    param($Disease, [object[]]$Rows, [datetimeoffset]$Now, [string]$Mode)

    if ($Disease.cropName -ne '고추' -or $Disease.sickNameKor -ne '탄저병') {
        throw 'NCPMS 자료의 작물·병명이 고추·탄저병과 다릅니다.'
    }
    if ($Rows.Count -eq 0) { throw '예보 CSV가 비어 있습니다.' }
    foreach ($field in @('symptoms', 'developmentCondition')) {
        if ([string]::IsNullOrWhiteSpace([string]$Disease.$field)) {
            throw "NCPMS 근거 필드가 없습니다: $field"
        }
    }

    $culture = [Globalization.CultureInfo]::InvariantCulture
    $parsed = @()
    $seen = @{}
    $releaseId = $null
    foreach ($row in $Rows) {
        foreach ($field in @('forecast_date','forecast_time_kst','base_date','base_time',
                             'nx','ny','precipitation_type','data_kind')) {
            if ([string]::IsNullOrWhiteSpace([string]$row.$field)) {
                throw "CSV 필수값이 없습니다: $field"
            }
        }
        if ($row.data_kind -ne 'forecast') { throw '예보 CSV만 사용할 수 있습니다.' }
        if ($row.nx -ne '91' -or $row.ny -ne '107') {
            throw '테스트 밭의 예보 격자(91, 107)와 다릅니다.'
        }
        $currentRelease = "$($row.base_date)$($row.base_time)"
        if ($null -eq $releaseId) { $releaseId = $currentRelease }
        if ($currentRelease -ne $releaseId) { throw '여러 발표 시각이 섞여 있습니다.' }
        $time = [datetimeoffset]::ParseExact(
            "$($row.forecast_date)$($row.forecast_time_kst)+09:00",
            'yyyyMMddHHmmzzz', $culture
        )
        $key = $time.ToString('o')
        if ($seen.ContainsKey($key)) { throw '예보 시각이 중복됩니다.' }
        $seen[$key] = $true
        # KMA short-range forecast PTY codes only. Unknown is never treated as dry.
        if ([string]$row.precipitation_type -notin @('0','1','2','3','4')) {
            throw "알 수 없는 강수형태 코드: $($row.precipitation_type)"
        }
        $parsed += [pscustomobject]@{time=$time; row=$row}
    }
    $parsed = @($parsed | Sort-Object time)
    $issued = [datetimeoffset]::ParseExact($releaseId + '+09:00', 'yyyyMMddHHmmzzz', $culture)
    if ($Mode -eq 'live' -and $issued -gt $Now) { throw '발표 시각이 현재보다 미래입니다.' }
    $selected = @($parsed | Where-Object { $Mode -eq 'replay' -or $_.time -ge $Now })
    $rain = @($selected | Where-Object { $_.row.precipitation_type -in @('1','2','4') })
    $items = @(
        [ordered]@{
            id='inspect-fruit'; title='과실에 의심 증상이 있는지 확인'; status='미확인'
            trigger='사용자가 실행한 기본 점검표'; diagnosis=$false
            evidence=[ordered]@{source='NCPMS'; service_code='SVC05'; sick_key='D00000195'
                field='symptoms'; text=(Convert-ToPlainText $Disease.symptoms)}
        },
        [ordered]@{
            id='check-previous-disease'; title='이전에 병든 부위와 잔재물의 관리 여부 확인'; status='미확인'
            trigger='과거 관리 여부를 묻는 기본 질문'; diagnosis=$false
            evidence=[ordered]@{source='NCPMS'; service_code='SVC05'; sick_key='D00000195'
                field='developmentCondition'; text=(Convert-ToPlainText $Disease.developmentCondition)}
        }
    )
    if ($rain.Count -gt 0) {
        $items += [ordered]@{
            id='rain-fruit-check'; title='비 예보 전후 과실 상태 확인'; status='미확인'
            trigger='강수형태 코드 1·2·4가 있는 제공 시각'; diagnosis=$false
            evidence=[ordered]@{source='NCPMS'; service_code='SVC05'; sick_key='D00000195'
                field='developmentCondition'; text=(Convert-ToPlainText $Disease.developmentCondition)}
            forecast_evidence=@($rain | ForEach-Object {
                [ordered]@{time_kst=$_.time.ToString('yyyy-MM-ddTHH:mm:sszzz')
                    precipitation_type=$_.row.precipitation_type
                    precipitation_raw=$_.row.precipitation_raw}
            })
            note='근거를 바탕으로 만든 점검 안내이며 NCPMS 공식 예측·발병확률이 아닙니다.'
        }
    }
    $state = 'available'
    if ($selected.Count -eq 0) { $state = 'no_future_points' }
    return [ordered]@{
        schema_version=1; mode=$Mode; test_data=$false
        generated_at_kst=$Now.ToOffset([timespan]::FromHours(9)).ToString('o')
        farm=[ordered]@{name='안동 와룡 테스트 고추밭'; nx=91; ny=107; stdg_cd='4717031022'}
        forecast=[ordered]@{
            issued_at_kst=$issued.ToString('o'); state=$state
            first_point_kst=$parsed[0].time.ToString('o'); last_point_kst=$parsed[-1].time.ToString('o')
            selected_points=$selected.Count; rain_points=$rain.Count
            note='제공 시각만 검사합니다. 빈 시간은 보간하지 않으며, 강수량·위험도·지속시간을 계산하지 않습니다.'
        }
        allowed_statuses=@('미확인','했어요','나중에','모르겠어요')
        items=$items
    }
}

if ($SelfTest) {
    # Synthetic fixtures only; never saved as actual weather or checklist data.
    $d=[pscustomobject]@{cropName='고추'; sickNameKor='탄저병'
        symptoms='테스트 증상'; developmentCondition='테스트 근거'}
    $r=[pscustomobject]@{forecast_date='20261109'; forecast_time_kst='0900'
        base_date='20261108'; base_time='0800'; nx='91'; ny='107'
        precipitation_type='0'; precipitation_raw='강수없음'; data_kind='forecast'}
    $now=[datetimeoffset]::Parse('2026-11-08T12:00:00+09:00')
    $dry=New-FarmChecklist $d @($r) $now 'live'
    if (@($dry.items | Where-Object { $_.id -eq 'rain-fruit-check' }).Count -ne 0) {
        throw 'FAIL: dry forecast generated rain task'
    }
    Write-Host 'PASS: dry forecast excludes rain task'
    $r.precipitation_type='1'; $r.precipitation_raw='1mm 미만'
    $wet=New-FarmChecklist $d @($r) $now 'live'
    if (@($wet.items | Where-Object { $_.id -eq 'rain-fruit-check' }).Count -ne 1) {
        throw 'FAIL: rain task missing'
    }
    Write-Host 'PASS: rain forecast includes one rain task'
    $expired=New-FarmChecklist $d @($r) $now.AddDays(5) 'live'
    if ($expired.forecast.state -ne 'no_future_points' -or $expired.items.Count -ne 2) {
        throw 'FAIL: expired forecast used for rain task'
    }
    Write-Host 'PASS: expired forecast excludes rain task'
    $r.precipitation_type='unknown'; $rejected=$false
    try { $null=New-FarmChecklist $d @($r) $now 'live' } catch { $rejected=$true }
    if (-not $rejected) { throw 'FAIL: unknown code accepted' }
    Write-Host 'PASS: unknown precipitation code rejected'
    exit 0
}

$dataDir = Join-Path $PSScriptRoot 'data'
$diseasePath = Join-Path $dataDir 'ncpms-pepper-anthracnose-detail.json'
if (-not (Test-Path -LiteralPath $diseasePath)) { throw "파일이 없습니다: $diseasePath" }
if ([string]::IsNullOrWhiteSpace($ForecastPath)) {
    $source = Get-ChildItem -LiteralPath $dataDir -Filter 'forecast-*-hourly.csv' |
        Sort-Object Name -Descending | Select-Object -First 1
    if ($null -eq $source) { throw '시간별 예보 CSV가 없습니다.' }
    $ForecastPath=$source.FullName
}
$disease = (Get-Content -LiteralPath $diseasePath -Raw -Encoding UTF8 | ConvertFrom-Json).service
$rows = @(Import-Csv -LiteralPath $ForecastPath -Encoding UTF8)
$now = [datetimeoffset]::UtcNow.ToOffset([timespan]::FromHours(9))
$mode='live'
if ($Replay) { $mode='replay' }
$result=New-FarmChecklist $disease $rows $now $mode
$result['input_files']=[ordered]@{disease=[IO.Path]::GetFileName($diseasePath)
    forecast=[IO.Path]::GetFileName($ForecastPath)}
# A fresh file preserves previous responses and completed checklists.
$outputPath=Join-Path $dataDir ('checklist-' + $mode + '-' + $now.ToString('yyyyMMdd-HHmmss') + '-' + [guid]::NewGuid().ToString('N').Substring(0,8) + '.json')
$result | ConvertTo-Json -Depth 20 | Set-Content -LiteralPath $outputPath -Encoding UTF8
Write-Host 'Mode:' $mode
Write-Host 'Forecast state:' $result.forecast.state
Write-Host 'Selected forecast points:' $result.forecast.selected_points
Write-Host 'Rain forecast points:' $result.forecast.rain_points
$result.items | ForEach-Object { [pscustomobject]@{id=$_.id; title=$_.title; status=$_.status} } |
    Format-Table -AutoSize
Write-Host 'Saved:' $outputPath
Write-Host 'This is a new checklist; previous responses were not merged.'
