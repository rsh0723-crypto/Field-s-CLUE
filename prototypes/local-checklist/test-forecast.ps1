$ErrorActionPreference = "Stop"

# Read the key from .env beside this script.
$envPath = Join-Path $PSScriptRoot ".env"
$apiKey = $null

foreach ($line in Get-Content -LiteralPath $envPath -Encoding UTF8) {
    if ($line -match '^\s*ShortTerm_Forecast_OPENAPI_KEY\s*=\s*(.*?)\s*$') {
        $value = $Matches[1]

        if ($value.StartsWith('"') -or $value.StartsWith("'")) {
            $quote = $value.Substring(0, 1)
            if ($value.Length -lt 2 -or -not $value.EndsWith($quote)) {
                throw "Check quotes around the API key."
            }
            $apiKey = $value.Substring(1, $value.Length - 2)
        }
        else {
            $apiKey = ($value -replace '\s+#.*$', '').Trim()
        }
    }
}

if ([string]::IsNullOrWhiteSpace($apiKey)) {
    throw "ShortTerm_Forecast_OPENAPI_KEY is missing in .env."
}

# Accept either the encoded or decoded portal key.
if ($apiKey -match '%[0-9A-Fa-f]{2}') {
    $apiKey = [uri]::UnescapeDataString($apiKey)
}

# KMA Lambert conformal conic grid conversion.
$lat = 36.6186161
$lon = 128.7696344

$rad = [Math]::PI / 180
$re = 6371.00877 / 5
$slat1 = 30 * $rad
$slat2 = 60 * $rad
$olon = 126 * $rad
$olat = 38 * $rad

$sn = [Math]::Log([Math]::Cos($slat1) / [Math]::Cos($slat2)) /
      [Math]::Log(
          [Math]::Tan([Math]::PI / 4 + $slat2 / 2) /
          [Math]::Tan([Math]::PI / 4 + $slat1 / 2)
      )

$sf = [Math]::Pow(
    [Math]::Tan([Math]::PI / 4 + $slat1 / 2), $sn
) * [Math]::Cos($slat1) / $sn

$ro = $re * $sf / [Math]::Pow(
    [Math]::Tan([Math]::PI / 4 + $olat / 2), $sn
)

$ra = $re * $sf / [Math]::Pow(
    [Math]::Tan([Math]::PI / 4 + $lat * $rad / 2), $sn
)

$theta = ($lon * $rad - $olon) * $sn

$nx = [int][Math]::Floor($ra * [Math]::Sin($theta) + 43 + 0.5)
$ny = [int][Math]::Floor($ro - $ra * [Math]::Cos($theta) + 136 + 0.5)

# Select a release at least one hour old, using Korea time.
$koreaNow = [DateTimeOffset]::UtcNow.ToOffset([TimeSpan]::FromHours(9))
$cutoff = $koreaNow.AddHours(-1)
$releaseHours = @(2, 5, 8, 11, 14, 17, 20, 23)
$release = $null

foreach ($dayOffset in @(-1, 0)) {
    foreach ($hour in $releaseHours) {
        $candidate = $cutoff.Date.AddDays($dayOffset).AddHours($hour)
        if ($candidate -le $cutoff.DateTime) {
            if ($null -eq $release -or $candidate -gt $release) {
                $release = $candidate
            }
        }
    }
}

try {
    $parameters = [ordered]@{
        serviceKey = $apiKey
        pageNo     = "1"
        numOfRows  = "1000"
        dataType   = "JSON"
        base_date  = $release.ToString("yyyyMMdd")
        base_time  = $release.ToString("HHmm")
        nx         = "$nx"
        ny         = "$ny"
    }

    $query = ($parameters.GetEnumerator() | ForEach-Object {
        "{0}={1}" -f $_.Key, [uri]::EscapeDataString([string]$_.Value)
    }) -join "&"

    $requestUri = "https://apis.data.go.kr/1360000/VilageFcstInfoService_2.0/getVilageFcst?$query"

    $response = Invoke-WebRequest `
        -Uri $requestUri `
        -UseBasicParsing `
        -MaximumRedirection 0 `
        -TimeoutSec 30

    $content = $response.Content
    if ($content -is [byte[]]) {
        $content = [Text.Encoding]::UTF8.GetString($content)
    }

    $content = ([string]$content).Replace($apiKey, "[REDACTED]")
    $content = $content.Replace(
        [uri]::EscapeDataString($apiKey), "[REDACTED]"
    )

    Write-Host "HTTP status:" $response.StatusCode
    Write-Host "Grid: nx=$nx ny=$ny"
    Write-Host "Release (KST):" $release.ToString("yyyy-MM-dd HH:mm")

    # Authentication errors may arrive as XML despite dataType=JSON.
    if (-not $content.TrimStart().StartsWith("{")) {
        Write-Output $content
        throw "Expected JSON. See the server response above."
    }

    $data = $content | ConvertFrom-Json
    $header = $data.response.header

    Write-Host "API code:" $header.resultCode
    Write-Host "API message:" $header.resultMsg

    if ($header.resultCode -ne "00") {
        throw "API returned an error."
    }

    $items = @($data.response.body.items.item)
    if ($items.Count -eq 0 -or $null -eq $items[0]) {
        throw "No forecast items returned."
    }

    Write-Host "Received items:" $items.Count
    Write-Host "Total items:" $data.response.body.totalCount

    $dataDir = Join-Path $PSScriptRoot "data"
    New-Item -ItemType Directory -Path $dataDir -Force | Out-Null

    $filename = "forecast-{0}-{1}.json" -f `
        $release.ToString("yyyyMMdd"), $release.ToString("HHmm")

    $outputPath = Join-Path $dataDir $filename
    $content | Set-Content -LiteralPath $outputPath -Encoding UTF8

    Write-Host "Saved:" $outputPath

    $items |
        Where-Object { $_.category -in @("TMP", "REH", "POP", "PTY", "PCP") } |
        Select-Object -First 20 fcstDate, fcstTime, category, fcstValue |
        Format-Table -AutoSize

    if ([int]$data.response.body.totalCount -gt $items.Count) {
        Write-Host "More pages exist. This file contains page 1 only."
    }
}
catch {
    Write-Host "Forecast test failed."
    if ($null -ne $_.Exception.Response) {
        Write-Host "HTTP status:" ([int]$_.Exception.Response.StatusCode)
    }
    Write-Host "Exception type:" $_.Exception.GetType().Name
    Write-Host "Do not share the request URL or full error details."
}
finally {
    if ($null -ne $parameters) { $parameters.Clear() }
    Remove-Variable apiKey, value, line, query, requestUri `
        -ErrorAction SilentlyContinue
}