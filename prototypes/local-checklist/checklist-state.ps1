[CmdletBinding()]
param(
    [ValidateSet('Generate','Respond','Show','SelfTest')]
    [string]$Action = 'Generate',
    [string]$ItemId = '',
    [ValidateSet('pending','done','later','unsure')]
    [string]$Status = 'pending',
    [string]$ChecklistPath = '',
    [string]$ForecastPath = ''
)
$ErrorActionPreference = 'Stop'

function Read-JsonFile([string]$Path) {
    return Get-Content -LiteralPath $Path -Raw -Encoding UTF8 | ConvertFrom-Json
}
function Write-JsonAtomic($Value, [string]$Path) {
    $temp = $Path + '.' + [guid]::NewGuid().ToString('N') + '.tmp'
    try {
        $Value | ConvertTo-Json -Depth 30 |
            Set-Content -LiteralPath $temp -Encoding UTF8
        if (Test-Path -LiteralPath $Path) {
            # Same-directory atomic replacement, preserving the last version.
            [IO.File]::Replace($temp, $Path, $Path + '.bak')
        } else {
            [IO.File]::Move($temp, $Path)
        }
    } finally {
        if (Test-Path -LiteralPath $temp) { Remove-Item -LiteralPath $temp }
    }
}
function Get-ResponseKey($Checklist, $Item) {
    $scope = "farm:$($Checklist.farm.stdg_cd):$($Checklist.farm.nx):$($Checklist.farm.ny)|disease:D00000195"
    switch ($Item.id) {
        'inspect-fruit' { return "$scope|basic:inspect-fruit" }
        'check-previous-disease' { return "$scope|basic:check-previous-disease" }
        'rain-fruit-check' {
            if ([string]::IsNullOrWhiteSpace($Checklist.forecast.issued_at_kst)) {
                throw 'Rain task has no forecast release time.'
            }
            return "$scope|rain:$($Checklist.forecast.issued_at_kst)"
        }
        default { throw 'Unknown checklist item ID.' }
    }
}
function Set-ItemResponses($Checklist, $State) {
    foreach ($item in $Checklist.items) {
        $key = Get-ResponseKey $Checklist $item
        $matches = @($State.responses | Where-Object { $_.key -eq $key })
        if ($matches.Count -gt 1) { throw 'Duplicate saved response keys.' }
        $code = 'pending'; $updated = $null
        if ($matches.Count -eq 1) {
            $code = $matches[0].status_code
            $updated = $matches[0].updated_at_kst
        }
        if ($code -notin @('pending','done','later','unsure')) {
            throw 'Unknown saved response status.'
        }
        $labels = @{pending='미확인'; done='했어요'; later='나중에'; unsure='모르겠어요'}
        $item.status = $labels[$code]
        $item | Add-Member -NotePropertyName status_code -NotePropertyValue $code -Force
        $item | Add-Member -NotePropertyName response_key -NotePropertyValue $key -Force
        $item | Add-Member -NotePropertyName response_updated_at_kst -NotePropertyValue $updated -Force
    }
}
function Save-Response($Checklist, $State, [string]$Id, [string]$Code) {
    $matches = @($Checklist.items | Where-Object { $_.id -eq $Id })
    if ($matches.Count -ne 1) { throw 'Item ID not found uniquely in the selected checklist.' }
    if ($Code -notin @('pending','done','later','unsure')) { throw 'Unknown response status.' }
    $key = Get-ResponseKey $Checklist $matches[0]
    $timestamp = [datetimeoffset]::UtcNow.ToOffset([timespan]::FromHours(9)).ToString('o')
    $entry = [pscustomobject]@{key=$key; item_id=$Id; status_code=$Code; updated_at_kst=$timestamp}
    $State.responses = @($State.responses | Where-Object { $_.key -ne $key }) + @($entry)
}
function Assert-LiveChecklist($Checklist) {
    if ($Checklist.mode -ne 'live' -or $Checklist.test_data -ne $false) {
        throw 'Only real live checklists can update this response store.'
    }
    if ($Checklist.farm.stdg_cd -ne '4717031022' -or
        $Checklist.farm.nx -ne 91 -or $Checklist.farm.ny -ne 107) {
        throw 'Checklist belongs to a different farm.'
    }
}
function Show-Checklist($Checklist) {
    $Checklist.items | Select-Object id,title,status,status_code | Format-Table -AutoSize
    $remaining = @($Checklist.items | Where-Object { $_.status_code -ne 'done' })
    Write-Host 'Remaining items:' $remaining.Count
}

if ($Action -eq 'SelfTest') {
    $tempDir = Join-Path ([IO.Path]::GetTempPath()) ('farm-state-test-' + [guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $tempDir | Out-Null
    try {
        $path=Join-Path $tempDir 'responses.json'
        $fixture=[pscustomobject]@{
            farm=[pscustomobject]@{stdg_cd='4717031022';nx=91;ny=107}
            forecast=[pscustomobject]@{issued_at_kst='2026-11-08T08:00:00+09:00'}
            items=@(
                [pscustomobject]@{id='inspect-fruit';status='미확인'},
                [pscustomobject]@{id='rain-fruit-check';status='미확인'}
            )
        }
        $state=[pscustomobject]@{schema_version=1;responses=@()}
        Save-Response $fixture $state 'inspect-fruit' 'done'
        Write-JsonAtomic $state $path
        $loaded=Read-JsonFile $path
        Set-ItemResponses $fixture $loaded
        if ($fixture.items[0].status_code -ne 'done') { throw 'FAIL: response persistence' }
        Write-Host 'PASS: saved response survives disk reload'
        Save-Response $fixture $loaded 'rain-fruit-check' 'done'
        Write-JsonAtomic $loaded $path
        $loaded=Read-JsonFile $path
        Set-ItemResponses $fixture $loaded
        if ($fixture.items[1].status_code -ne 'done') { throw 'FAIL: same release' }
        Write-Host 'PASS: rain completion retained for same release'
        $fixture.forecast.issued_at_kst='2026-11-08T11:00:00+09:00'
        Set-ItemResponses $fixture $loaded
        if ($fixture.items[1].status_code -ne 'pending' -or $fixture.items[0].status_code -ne 'done') {
            throw 'FAIL: new release scoping'
        }
        Write-Host 'PASS: new rain release starts pending; basic completion remains'
        Save-Response $fixture $loaded 'inspect-fruit' 'pending'
        Write-JsonAtomic $loaded $path
        Set-ItemResponses $fixture (Read-JsonFile $path)
        if ($fixture.items[0].status_code -ne 'pending') { throw 'FAIL: reset' }
        Write-Host 'PASS: completion can be reset'
        $rejected=$false
        try { Save-Response $fixture $loaded 'invalid-id' 'done' } catch { $rejected=$true }
        if (-not $rejected) { throw 'FAIL: invalid ID accepted' }
        Write-Host 'PASS: invalid item ID rejected'
    } finally {
        Remove-Item -LiteralPath $tempDir -Recurse -Force
    }
    exit 0
}

$dataDir=Join-Path $PSScriptRoot 'data'
if (-not (Test-Path -LiteralPath $dataDir)) { throw 'data folder not found.' }
$statePath=Join-Path $dataDir 'checklist-responses.json'
$state=[pscustomobject]@{schema_version=1;responses=@()}
if (Test-Path -LiteralPath $statePath) {
    $state=Read-JsonFile $statePath
    if ($state.schema_version -ne 1 -or $null -eq $state.responses) {
        throw 'Invalid response store. Existing file was not overwritten.'
    }
}
if ($Action -eq 'Generate') {
    $builder=Join-Path $PSScriptRoot 'build-checklist.ps1'
    if (-not (Test-Path -LiteralPath $builder)) { throw 'build-checklist.ps1 not found.' }
    $before=@(Get-ChildItem -LiteralPath $dataDir -Filter 'checklist-live-*.json' | ForEach-Object FullName)
    $arguments=@{}
    if (-not [string]::IsNullOrWhiteSpace($ForecastPath)) { $arguments['ForecastPath']=$ForecastPath }
    & $builder @arguments | Out-Host
    $created=@(Get-ChildItem -LiteralPath $dataDir -Filter 'checklist-live-*.json' |
        Where-Object { $_.FullName -notin $before })
    if ($created.Count -ne 1) { throw 'Expected exactly one newly generated checklist.' }
    $ChecklistPath=$created[0].FullName
} elseif ([string]::IsNullOrWhiteSpace($ChecklistPath)) {
    $latest=Get-ChildItem -LiteralPath $dataDir -Filter 'checklist-live-*.json' |
        Sort-Object Name -Descending | Select-Object -First 1
    if ($null -eq $latest) { throw 'No live checklist found. Run Generate first.' }
    $ChecklistPath=$latest.FullName
}
$checklist=Read-JsonFile $ChecklistPath
Assert-LiveChecklist $checklist
if ($Action -eq 'Respond') {
    if ([string]::IsNullOrWhiteSpace($ItemId)) { throw 'Respond requires -ItemId.' }
    if (-not $PSBoundParameters.ContainsKey('Status')) { throw 'Respond requires -Status.' }
    Save-Response $checklist $state $ItemId $Status
    Write-JsonAtomic $state $statePath
    Write-Host 'Response saved:' $statePath
}
Set-ItemResponses $checklist $state
if ($Action -eq 'Generate') {
    Write-JsonAtomic $checklist $ChecklistPath
}
Write-Host 'Checklist:' $ChecklistPath
Write-Host 'Merged response state (use this table):'
Show-Checklist $checklist
Write-Host 'Historical checklist snapshots are not modified by Respond or Show.'
