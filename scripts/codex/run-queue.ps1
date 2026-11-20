<#
.SYNOPSIS
  여러 WP를 순서대로 run-wp.ps1 로 실행한다. 각 WP는 origin/main 기준의 별도 worktree·PR이 된다.

.DESCRIPTION
  기본 목록은 서로 의존하지 않는 WP만 담는다(docs/codex-handoff.md §3a).
  WP14처럼 선행 WP가 필요한 작업은 선행 PR이 main에 병합된 뒤 따로 실행한다(run-wp.ps1이 확인 후 멈춤).
  이미 PR이 있거나 선행 작업·결정이 남은 WP는 건너뛴다(종료 코드 2). 한 WP가 실패하면 기본적으로 거기서 멈춘다.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\codex\run-queue.ps1
  powershell -ExecutionPolicy Bypass -File scripts\codex\run-queue.ps1 -Wps WP12,WP16 -ContinueOnError
#>
param(
    [string[]]$Wps = @('WP12', 'WP13', 'WP15', 'WP16', 'WP17'),
    [string]$Model = $null,
    [int]$TimeoutMinutes = 90,
    [switch]$ContinueOnError
)

. "$PSScriptRoot\_common.ps1"

# powershell -File 로 넘기면 "WP12,WP16"이 문자열 하나로 들어오므로 쉼표로 다시 나눈다.
$Wps = @($Wps | ForEach-Object { $_ -split '[,\s]+' } | Where-Object { $_ })

$results = @()
foreach ($wp in $Wps) {
    Write-Step "큐: $wp 시작"
    $params = @{ Wp = $wp; TimeoutMinutes = $TimeoutMinutes }
    if ($Model) { $params['Model'] = $Model }
    & "$PSScriptRoot\run-wp.ps1" @params
    $code = $LASTEXITCODE
    $result = '완료'
    if ($code -eq 2) { $result = '건너뜀' } elseif ($code -ne 0) { $result = '실패' }
    $results += [pscustomobject]@{ WP = $wp; ExitCode = $code; Result = $result }
    if ($code -ne 0 -and $code -ne 2 -and -not $ContinueOnError) {
        Write-Warn "$wp 가 종료 코드 $code 로 끝나 큐를 멈춥니다. 남은 작업: $(($Wps | Select-Object -Skip ($results.Count)) -join ', ')"
        break
    }
}

Write-Step '큐 결과'
$results | Format-Table -AutoSize | Out-Host
