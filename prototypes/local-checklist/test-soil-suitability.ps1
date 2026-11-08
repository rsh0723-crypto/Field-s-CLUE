$ErrorActionPreference = "Stop"

$envPath = Join-Path $PSScriptRoot ".env"
$apiKey = $null

foreach ($line in Get-Content -LiteralPath $envPath -Encoding UTF8) {
    if ($line -match '^\s*Soil_Properties_Statistics_OPENAPI_KEY\s*=\s*(.*?)\s*$') {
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
    throw "Soil_Properties_Statistics_OPENAPI_KEY is missing."
}

if ($apiKey -match '%[0-9A-Fa-f]{2}') {
    $apiKey = [uri]::UnescapeDataString($apiKey)
}

try {
    $parameters = [ordered]@{
        serviceKey  = $apiKey
        STDG_CD     = "4717031022"
        soil_Crop_CD = "CR022"
    }

    $query = ($parameters.GetEnumerator() | ForEach-Object {
        "{0}={1}" -f $_.Key, [uri]::EscapeDataString([string]$_.Value)
    }) -join "&"

    $endpoint = "https://apis.data.go.kr/1390802/SoilEnviron/SoilFitStat/V2/getSoilCropFitInfo"

    $response = Invoke-WebRequest `
        -Uri "$endpoint`?$query" `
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

    [xml]$xml = $content
    $header = $xml.response.header

    if ($null -eq $header) {
        Write-Output $content
        throw "Unexpected XML response structure."
    }

    Write-Host "API code:" $header.result_Code
    Write-Host "API message:" $header.result_Msg

    if ([string]$header.result_Code -ne "200") {
        Write-Output $content
        throw "API returned an error or no data."
    }

    $items = @($xml.SelectNodes("/response/body/items/item"))
    if ($items.Count -eq 0) {
        throw "No soil items returned."
    }

    Write-Host "Received items:" $items.Count

    foreach ($item in $items) {
        $item.ChildNodes |
            Where-Object { $_.NodeType -eq "Element" } |
            ForEach-Object {
                [pscustomobject]@{
                    Field = $_.Name
                    Value = $_.InnerText
                }
            } |
            Format-Table -AutoSize
    }

    $dataDir = Join-Path $PSScriptRoot "data"
    New-Item -ItemType Directory -Path $dataDir -Force | Out-Null

    $outputPath = Join-Path $dataDir "soil-pepper-suitability-4717031022.xml"
    $content | Set-Content -LiteralPath $outputPath -Encoding UTF8

    Write-Host "Saved:" $outputPath
}
catch {
    Write-Host "Soil test failed."

    if ($null -ne $_.Exception.Response) {
        Write-Host "HTTP status:" ([int]$_.Exception.Response.StatusCode)
    }

    Write-Host "Exception type:" $_.Exception.GetType().Name
    Write-Host "Do not share the request URL or full error details."
}
finally {
    if ($null -ne $parameters) { $parameters.Clear() }

    Remove-Variable apiKey, value, line, query `
        -ErrorAction SilentlyContinue
}