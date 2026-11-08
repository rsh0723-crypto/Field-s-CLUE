$ErrorActionPreference = "Stop"

$dataDir = Join-Path $PSScriptRoot "data"

# Select the most recently saved forecast.
$source = Get-ChildItem -LiteralPath $dataDir -Filter "forecast-*.json" |
    Sort-Object LastWriteTime -Descending |
    Select-Object -First 1

if ($null -eq $source) {
    throw "No forecast JSON file found in data."
}

$data = Get-Content -LiteralPath $source.FullName -Raw -Encoding UTF8 |
    ConvertFrom-Json

if ($data.response.header.resultCode -ne "00") {
    throw "The saved file does not contain a successful forecast response."
}

$items = @($data.response.body.items.item)

if ($items.Count -eq 0 -or $null -eq $items[0]) {
    throw "No forecast items found."
}

$wanted = @("TMP", "REH", "POP", "PTY", "PCP")

$rows = @(
    $items |
        Where-Object { $_.category -in $wanted } |
        Group-Object -Property fcstDate, fcstTime |
        ForEach-Object {
            $group = $_.Group
            $first = $group[0]
            $values = @{}

            foreach ($item in $group) {
                if ($values.ContainsKey([string]$item.category)) {
                    throw "Duplicate category for a forecast time."
                }
                $values[[string]$item.category] = $item.fcstValue
            }

            [pscustomobject][ordered]@{
                base_date           = $first.baseDate
                base_time           = $first.baseTime
                forecast_date       = $first.fcstDate
                forecast_time_kst   = $first.fcstTime
                nx                  = $first.nx
                ny                  = $first.ny
                temperature_c       = $values["TMP"]
                humidity_pct        = $values["REH"]
                rain_probability_pct = $values["POP"]
                precipitation_type  = $values["PTY"]
                precipitation_raw   = $values["PCP"]
                data_kind           = "forecast"
            }
        } |
        Sort-Object forecast_date, forecast_time_kst
)

if ($rows.Count -eq 0) {
    throw "No matching weather categories found."
}

$outputPath = Join-Path $dataDir ($source.BaseName + "-hourly.csv")

$rows | Export-Csv `
    -LiteralPath $outputPath `
    -NoTypeInformation `
    -Encoding UTF8

Write-Host "Source:" $source.Name
Write-Host "Hourly rows:" $rows.Count
Write-Host "Saved:" $outputPath

if ([int]$data.response.body.totalCount -gt $items.Count) {
    Write-Host "WARNING: Source contains only part of the API result."
}

$rows |
    Select-Object -First 12 forecast_date, forecast_time_kst,
        temperature_c, humidity_pct, rain_probability_pct,
        precipitation_raw |
    Format-Table -AutoSize
    