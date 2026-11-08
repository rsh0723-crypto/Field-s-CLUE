$envPath = Join-Path $PSScriptRoot ".env"

if (-not (Test-Path -LiteralPath $envPath)) {
    throw ".env file not found."
}

$apiKey = $null

foreach ($line in Get-Content -LiteralPath $envPath -Encoding UTF8) {
    if ($line -match '^\s*NCPMS_OPENAPI_KEY\s*=\s*(.*?)\s*$') {
        $value = $Matches[1]

        if ($value.StartsWith('"') -or $value.StartsWith("'")) {
            $quote = $value.Substring(0, 1)
            if ($value.Length -lt 2 -or -not $value.EndsWith($quote)) {
                throw "Check quotes around NCPMS_OPENAPI_KEY."
            }
            $apiKey = $value.Substring(1, $value.Length - 2)
        }
        else {
            $apiKey = ($value -replace '\s+#.*$', '').Trim()
        }
    }
}

if ([string]::IsNullOrWhiteSpace($apiKey)) {
    throw "NCPMS_OPENAPI_KEY is missing or empty in .env."
}

try {
    # Unicode escapes keep this script compatible with Windows PowerShell.
    $cropName = "$([char]0xACE0)$([char]0xCD94)"
    $diseaseName = "$([char]0xD0C4)$([char]0xC800)$([char]0xBCD1)"

    $parameters = [ordered]@{
        apiKey      = $apiKey
        serviceCode = "SVC05"
        sickKey     = "D00000195"
    }

    $query = ($parameters.GetEnumerator() | ForEach-Object {
        "{0}={1}" -f $_.Key, [uri]::EscapeDataString([string]$_.Value)
    }) -join "&"

    $requestUri = "https://ncpms.rda.go.kr/npmsAPI/service?$query"

    $response = Invoke-WebRequest `
        -Uri $requestUri `
        -Method Get `
        -UseBasicParsing `
        -MaximumRedirection 0 `
        -TimeoutSec 30 `
        -ErrorAction Stop

    $content = $response.Content

    if ($content -is [byte[]]) {
        $content = [System.Text.Encoding]::UTF8.GetString($content)
    }

    $content = ([string]$content).Replace($apiKey, "[REDACTED]")
    $content = $content.Replace(
        [uri]::EscapeDataString($apiKey), "[REDACTED]"
    )

    Write-Host "HTTP status:" $response.StatusCode
    Write-Output $content

    $dataDir = Join-Path $PSScriptRoot "data"
    New-Item -ItemType Directory -Path $dataDir -Force | Out-Null

# JSON 형식과 대상 확인 후 저장
    $parsed = $content | ConvertFrom-Json -ErrorAction Stop

    if ($parsed.service.cropName -ne $cropName -or
        $parsed.service.sickNameKor -ne $diseaseName) {
        throw "Unexpected crop or disease in response."
    }

    $outputPath = Join-Path $dataDir "ncpms-pepper-anthracnose-detail.json"

    $parsed | ConvertTo-Json -Depth 20 |
        Set-Content -LiteralPath $outputPath -Encoding UTF8

    Write-Host "Saved:" $outputPath
}

catch {
    Write-Host "Request failed."

    if ($null -ne $_.Exception.Response) {
        Write-Host "HTTP status:" ([int]$_.Exception.Response.StatusCode)
    }

    Write-Host "Exception type:" $_.Exception.GetType().Name
    Write-Host "Do not share the request URL or full error details."
}
finally {
    if ($null -ne $parameters) {
        $parameters.Clear()
    }

    Remove-Variable apiKey, value, line, query, requestUri `
        -ErrorAction SilentlyContinue
}