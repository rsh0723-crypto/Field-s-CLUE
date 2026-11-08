$ErrorActionPreference = "Stop"

$dataDir = Join-Path $PSScriptRoot "data"

$source = Get-ChildItem -LiteralPath $dataDir -Filter "forecast-*-hourly.csv" |
    Sort-Object LastWriteTime -Descending |
    Select-Object -First 1

if ($null -eq $source) {
    throw "No forecast CSV found."
}

$rows = @(Import-Csv -LiteralPath $source.FullName)

if ($rows.Count -eq 0) {
    throw "Forecast CSV is empty."
}

$summary = @(
    $rows |
        Group-Object forecast_date |
        ForEach-Object {
            $day = @($_.Group | Sort-Object forecast_time_kst)

            $times = @(
                foreach ($row in $day) {
                    [datetime]::ParseExact(
                        "$($row.forecast_date)$($row.forecast_time_kst)",
                        "yyyyMMddHHmm",
                        [Globalization.CultureInfo]::InvariantCulture
                    )
                }
            )

            $gaps = @(
                for ($i = 1; $i -lt $times.Count; $i++) {
                    ($times[$i] - $times[$i - 1]).TotalHours
                }
            )

            $temps = @($day | ForEach-Object {
                [double]::Parse(
                    $_.temperature_c,
                    [Globalization.CultureInfo]::InvariantCulture
                )
            })

            $humidity = @($day | ForEach-Object {
                [double]::Parse(
                    $_.humidity_pct,
                    [Globalization.CultureInfo]::InvariantCulture
                )
            })

            $pop = @($day | ForEach-Object {
                [double]::Parse(
                    $_.rain_probability_pct,
                    [Globalization.CultureInfo]::InvariantCulture
                )
            })

            $hourlyFullDay = (
                $times.Count -eq 24 -and
                $times[0].Hour -eq 0 -and
                $times[-1].Hour -eq 23 -and
                @($gaps | Where-Object { $_ -ne 1 }).Count -eq 0
            )

            [pscustomobject][ordered]@{
                forecast_date = $_.Name
                point_count = $day.Count
                first_time_kst = $day[0].forecast_time_kst
                last_time_kst = $day[-1].forecast_time_kst
                step_hours_within_day = (
                    $gaps | Sort-Object -Unique
                ) -join "/"
                full_hourly_day = $hourlyFullDay
                min_sampled_temp_c = ($temps | Measure-Object -Minimum).Minimum
                max_sampled_temp_c = ($temps | Measure-Object -Maximum).Maximum
                max_sampled_humidity_pct = (
                    $humidity | Measure-Object -Maximum
                ).Maximum
                max_rain_probability_pct = (
                    $pop | Measure-Object -Maximum
                ).Maximum
                precipitation_types = (
                    $day.precipitation_type | Sort-Object -Unique
                ) -join "/"
                precipitation_raw_values = (
                    $day.precipitation_raw | Sort-Object -Unique
                ) -join "/"
                data_kind = "forecast"
            }
        } |
        Sort-Object forecast_date
)

$outputPath = Join-Path $dataDir (
    $source.BaseName -replace '-hourly$', '-daily'
)
$outputPath += ".csv"

$summary |
    Export-Csv -LiteralPath $outputPath -NoTypeInformation -Encoding UTF8

Write-Host "Source:" $source.Name
Write-Host "Saved:" $outputPath

$summary |
    Select-Object forecast_date, point_count,
        step_hours_within_day, full_hourly_day,
        min_sampled_temp_c, max_sampled_temp_c |
    Format-Table -AutoSize
    