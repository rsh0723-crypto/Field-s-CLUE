<#
.SYNOPSIS
  작업 패키지(WP) 하나를 로컬 Codex로 실행하고 Draft/일반 PR까지 만든다. 병합은 하지 않는다(C1).

.DESCRIPTION
  1. origin/main 기준으로 별도 git worktree와 브랜치 codex/<wp>-auto 를 만든다(현재 작업 폴더는 건드리지 않음).
  2. worktree에 의존성을 설치한다. .env는 복사하지 않는다(C3: 자동화에 실제 키를 주지 않음).
  3. docs/codex-kickoff-prompt.md 의 시작 프롬프트에 로컬 실행 규칙을 덧붙여 codex exec 로 실행한다.
     Codex는 네트워크 없는 sandbox에서 코드 수정과 검사만 한다. 커밋·push·PR은 이 스크립트가 한다.
  4. 금지 경로(.env, data/local/, uploads/ 등)가 바뀌었으면 커밋하지 않고 멈춘다.
  5. sandbox 밖에서 development.md 검사 명령을 다시 실행해 결과를 PR 본문에 붙인다.
  6. 검사 실패·'결정 필요'가 있으면 Draft PR, 아니면 일반 PR을 만든다.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\codex\run-wp.ps1 -Wp WP12
  powershell -ExecutionPolicy Bypass -File scripts\codex\run-wp.ps1 -Wp WP13 -DryRun
#>
param(
    [Parameter(Mandatory)] [ValidatePattern('^(?i)WP\d+[a-z]?$')] [string]$Wp,
    [string]$Repo = (Join-Path $PSScriptRoot '..\..'),
    [string]$WorktreeRoot = $null,
    [string]$Model = $null,
    [ValidateSet('', 'read-only', 'workspace-write', 'danger-full-access')] [string]$Sandbox = '',
    [int]$TimeoutMinutes = 90,
    [switch]$SkipInstall,
    [switch]$NoPush,
    [switch]$DryRun,
    [switch]$AllowLocked
)

. "$PSScriptRoot\_common.ps1"

$Wp = $Wp.ToUpper()
$wpLower = $Wp.ToLower()
$branch = "codex/$wpLower-auto"
if (-not $WorktreeRoot) {
    $homeDir = $env:USERPROFILE
    if (-not $homeDir) { $homeDir = $HOME }
    # OneDrive·한글 경로는 Next 빌드 감시와 도구 경로 문제가 잦아 사용자 폴더 아래 별도 위치를 기본값으로 쓴다.
    $WorktreeRoot = Join-Path $homeDir 'fields-clue-worktrees'
}

# --- 1. 도구와 저장소 확인 ---
Write-Step "$Wp 준비"
foreach ($tool in @('git')) { if (-not (Test-Command $tool)) { Stop-Run "$tool 을 찾지 못했습니다." } }
$codexFile = $null
if (-not $DryRun) { $codexFile = Get-CodexFile }
if (-not $NoPush -and -not $DryRun) {
    if (-not (Test-Command 'gh')) { Stop-Run 'GitHub CLI(gh)를 찾지 못했습니다. winget install GitHub.cli 후 gh auth login 하세요.' }
    $code = Invoke-Native -File 'gh' -Arguments @('auth', 'status') -AllowFail -Quiet
    if ($code -ne 0) { Stop-Run 'gh 로그인이 필요합니다: gh auth login' }
}

$repoRoot = Assert-GitRepo ((Resolve-Path -LiteralPath $Repo).ProviderPath)
Invoke-Native -File 'git' -Arguments @('-C', $repoRoot, 'fetch', 'origin', '--prune') -Quiet | Out-Null
$base = Get-GitOutput -Repo $repoRoot -Arguments @('rev-parse', '--short', 'origin/main')
Write-Note "기준: origin/main $base"

# --- 2. 인수인계 문서에서 WP 상태 확인 (origin/main 기준) ---
$handoff = Get-GitOutput -Repo $repoRoot -Arguments @('show', 'origin/main:docs/codex-handoff.md')
if (-not $handoff) { Stop-Run 'origin/main에서 docs/codex-handoff.md를 읽지 못했습니다.' }

$headingMatch = [regex]::Match($handoff, "(?m)^### $Wp\b(.*)$")
if (-not $headingMatch.Success) { Stop-Run "docs/codex-handoff.md 에 '### $Wp' 절이 없습니다." }
$heading = $headingMatch.Groups[1].Value.Trim()
Write-Note "작업: $Wp $heading"

if ([regex]::IsMatch($handoff, "(?m)^\| $Wp\b[^|]*\| #")) {
    Skip-Run "$Wp 는 '완료 기록' 표에 있습니다. 다시 실행하지 않습니다."
}
if ($heading -match '🔒' -and $heading -notmatch '🔓' -and -not $AllowLocked) {
    Skip-Run "$Wp 는 사람의 결정이 필요한 작업(🔒)입니다. 결정 후 문서를 고치거나 -AllowLocked 로 실행하세요."
}

# 선행 WP: 제목에 'WP13 필요'처럼 적힌 것이 main에 병합됐는지 확인한다.
foreach ($dep in [regex]::Matches($heading, 'WP\d+[a-z]?(?=[^()]*필요)')) {
    $depLower = $dep.Value.ToLower()
    $found = Get-GitOutput -Repo $repoRoot -Arguments @('log', 'origin/main', '--oneline', '-i', "--grep=codex/$depLower", "--grep=^$($dep.Value):")
    if (-not $found) { Skip-Run "선행 작업 $($dep.Value) 가 아직 main에 병합되지 않았습니다." }
}

# 같은 브랜치·PR이 이미 있으면 중복 실행하지 않는다.
if (Get-GitOutput -Repo $repoRoot -Arguments @('ls-remote', '--heads', 'origin', $branch)) {
    Skip-Run "원격에 $branch 가 이미 있습니다. 기존 PR을 확인하세요."
}
if (Get-GitOutput -Repo $repoRoot -Arguments @('rev-parse', '--verify', '--quiet', "refs/heads/$branch")) {
    Skip-Run "로컬에 $branch 브랜치가 이미 있습니다. 필요 없으면 git branch -D $branch 후 다시 실행하세요."
}

# 다른 에이전트(Claude 등)가 같은 WP를 열린 PR로 맡고 있으면 실행하지 않는다(docs/agent-coordination.md).
$openJson = (& gh pr list --repo $script:RepoSlug --state open --limit 100 --json number,title,headRefName 2>$null | Out-String)
if ($LASTEXITCODE -ne 0) { Stop-Run '열린 PR 목록을 확인하지 못했습니다. gh auth status 를 확인하세요.' }
$claimed = @($openJson | ConvertFrom-Json | Where-Object { $_.title -match "(?i)(?<![0-9a-z])$Wp(?![0-9a-z])" })
if ($claimed.Count -gt 0) {
    Skip-Run "열린 PR #$($claimed[0].number) ($($claimed[0].headRefName)) 이 $Wp 를 맡고 있습니다. 그 PR을 확인하세요."
}

$worktree = Join-Path $WorktreeRoot $wpLower
if (Test-Path -LiteralPath $worktree) { Skip-Run "worktree 폴더가 이미 있습니다: $worktree (git worktree remove 로 정리)" }

$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$runDir = Join-Path (Join-Path $WorktreeRoot '_runs') "$wpLower-$stamp"
New-Item -ItemType Directory -Force -Path $runDir | Out-Null

# --- 3. 프롬프트 만들기 (worktree를 만들기 전에 origin/main 문서로 만든다) ---
$kickoff = Get-GitOutput -Repo $repoRoot -Arguments @('show', 'origin/main:docs/codex-kickoff-prompt.md')
$block = [regex]::Match($kickoff, '(?s)```text\r?\n(.*?)\r?\n```')
if (-not $block.Success) { Stop-Run 'codex-kickoff-prompt.md 에서 ```text 블록을 찾지 못했습니다.' }
$prompt = $block.Groups[1].Value.Replace('{WP}', $Wp).Replace('{wp소문자}', $wpLower)

$prompt += @"


## 로컬 자동 실행 추가 규칙 (위 '작업 방식'보다 우선)
- 작업 폴더는 이미 ``$branch`` 브랜치의 git worktree다. 브랜치를 만들거나 바꾸지 않는다.
- git commit, git push, PR 생성, gh 명령을 하지 않는다. 변경은 작업 폴더에 남긴다. 실행 스크립트가 금지 경로 검사 후 커밋·push·PR을 한다.
- 네트워크는 꺼져 있고 의존성은 설치되어 있다. 새 패키지가 필요하면 설치를 시도하지 말고 멈춘 뒤 '결정 필요'에 적는다.
- .env 파일을 만들거나 읽지 않는다. 실제 키가 없다는 전제로 가짜 응답으로 시험한다.
- 대화형 질문을 할 수 없다. 멈춰야 하면 지금까지의 변경을 남기고 '결정 필요'에 질문을 적는다.
- 마지막 응답은 위 'PR 본문 형식' 그대로 쓰고, 첫 줄은 ``# ${Wp}: 한 줄 제목`` 으로 한다. 이 응답이 그대로 PR 본문이 된다.
  '결정 필요'가 없으면 그 항목에 정확히 '없음'이라고 쓴다.
"@

$promptFile = Join-Path $runDir 'prompt.md'
[System.IO.File]::WriteAllText($promptFile, $prompt, (New-Object System.Text.UTF8Encoding($false)))
Write-Note "프롬프트: $promptFile"

if ($DryRun) {
    Write-Step 'DryRun: 확인만 하고 멈춥니다. worktree·Codex 실행·PR은 하지 않았습니다.'
    Write-Note "브랜치 예정: $branch"
    Write-Note "worktree 예정: $worktree"
    exit 0
}

# --- 4. worktree와 의존성 ---
Write-Step "worktree 만들기: $worktree"
New-Item -ItemType Directory -Force -Path $WorktreeRoot | Out-Null
Invoke-Native -File 'git' -Arguments @('-C', $repoRoot, 'worktree', 'add', '-b', $branch, $worktree, 'origin/main') | Out-Null

if (-not $SkipInstall) {
    Write-Step '의존성 설치 (Codex 실행 전, 네트워크 있는 상태에서)'
    $installCode = Invoke-Uv -Arguments @('sync', '--project', 'backend', '--frozen') -WorkingDirectory $worktree -AllowFail
    if ($installCode -eq 0) {
        $installCode = Invoke-Native -File (Get-NpmFile) -Arguments @('ci') -WorkingDirectory (Join-Path $worktree 'frontend') -AllowFail
    }
    if ($installCode -ne 0) {
        # 다음 실행이 '이미 있음'으로 건너뛰지 않게 방금 만든 worktree와 브랜치를 지운다.
        Invoke-Native -File 'git' -Arguments @('-C', $repoRoot, 'worktree', 'remove', '--force', $worktree) -AllowFail -Quiet | Out-Null
        Invoke-Native -File 'git' -Arguments @('-C', $repoRoot, 'branch', '-D', $branch) -AllowFail -Quiet | Out-Null
        Stop-Run '의존성 설치에 실패해 worktree와 브랜치를 정리했습니다. 네트워크·uv·Node 버전을 확인하세요.'
    }
}

# --- 5. Codex 실행 ---
function ConvertTo-ArgString([string[]]$Items) {
    $quoted = foreach ($i in $Items) {
        if ($i -match '[\s"]') { '"' + ($i -replace '"', '\"') + '"' } else { $i }
    }
    return ($quoted -join ' ')
}

$lastMessage = Join-Path $runDir 'last-message.md'
$codexArgs = @('exec')
if ($Model) { $codexArgs += @('-m', $Model) }
if ($Sandbox) { $codexArgs += @('--sandbox', $Sandbox) } else { $codexArgs += '--full-auto' }
$codexArgs += @('-C', $worktree, '--output-last-message', $lastMessage, '-')

# Codex 안의 검사 명령이 네트워크·잠금 파일 갱신을 시도하지 않게 한다.
$savedEnv = @{}
foreach ($pair in @(@('UV_OFFLINE', '1'), @('UV_FROZEN', '1'), @('NEXT_TELEMETRY_DISABLED', '1'))) {
    $savedEnv[$pair[0]] = [Environment]::GetEnvironmentVariable($pair[0], 'Process')
    [Environment]::SetEnvironmentVariable($pair[0], $pair[1], 'Process')
}

Write-Step "Codex 실행 (최대 $TimeoutMinutes 분). 진행 내용은 아래에 표시됩니다."
try {
    $proc = Start-Process -FilePath $codexFile -ArgumentList (ConvertTo-ArgString $codexArgs) `
        -RedirectStandardInput $promptFile -NoNewWindow -PassThru
    $finished = $proc.WaitForExit($TimeoutMinutes * 60 * 1000)
    if (-not $finished) {
        try { $proc.Kill() } catch { }
        Write-Warn "제한 시간 $TimeoutMinutes 분을 넘겨 Codex를 중지했습니다. 남은 변경으로 Draft PR을 만듭니다."
        $codexExit = -1
    } else {
        $codexExit = $proc.ExitCode
    }
} finally {
    foreach ($k in $savedEnv.Keys) { [Environment]::SetEnvironmentVariable($k, $savedEnv[$k], 'Process') }
}
Write-Note "Codex 종료 코드: $codexExit"

# --- 6. 변경 확인과 금지 경로 검사 ---
$status = & git -C $worktree -c core.quotepath=false status --porcelain --untracked-files=all
$changed = @()
foreach ($line in $status) {
    if ($line.Length -gt 3) {
        $p = $line.Substring(3)
        if ($p -match ' -> ') { $p = ($p -split ' -> ')[-1] }
        $changed += $p.Trim('"')
    }
}
if ($changed.Count -eq 0) {
    Write-Step 'Codex가 파일을 바꾸지 않았습니다. PR을 만들지 않습니다.'
    Write-Note "마지막 응답: $lastMessage"
    Write-Note "정리: git -C `"$repoRoot`" worktree remove `"$worktree`"; git -C `"$repoRoot`" branch -D $branch"
    exit 1
}

$forbidden = @(Get-ForbiddenPaths $changed)
if ($forbidden.Count -gt 0) {
    Write-Warn ('커밋 금지 경로가 바뀌었습니다: ' + ($forbidden -join ', '))
    Stop-Run "커밋·push하지 않았습니다. $worktree 에서 직접 확인하세요."
}

# --- 7. sandbox 밖에서 검사 다시 실행 ---
Write-Step '검사 명령 다시 실행 (development.md)'
$checks = New-Object 'System.Collections.Generic.List[object]'
function Add-Check([string]$Name, [scriptblock]$Run) {
    Write-Note "실행: $Name"
    $code = & $Run
    $script:checks.Add([pscustomobject]@{ Name = $Name; Passed = ($code -eq 0); Code = $code })
}
Add-Check 'uv run --project backend ruff check backend' { Invoke-Uv -Arguments @('run', '--project', 'backend', 'ruff', 'check', 'backend') -WorkingDirectory $worktree -AllowFail }
Add-Check 'uv run --project backend pytest backend/tests' { Invoke-Uv -Arguments @('run', '--project', 'backend', 'pytest', 'backend/tests') -WorkingDirectory $worktree -AllowFail }
$frontendChanged = @($changed | Where-Object { $_ -like 'frontend/*' }).Count -gt 0
if ($frontendChanged) {
    $npm = Get-NpmFile
    $fe = Join-Path $worktree 'frontend'
    Add-Check 'npm run lint' { Invoke-Native -File $npm -Arguments @('run', 'lint') -WorkingDirectory $fe -AllowFail }
    Add-Check 'npm run typecheck' { Invoke-Native -File $npm -Arguments @('run', 'typecheck') -WorkingDirectory $fe -AllowFail }
    Add-Check 'npm run build' { Invoke-Native -File $npm -Arguments @('run', 'build') -WorkingDirectory $fe -AllowFail }
}
$allPassed = @($checks | Where-Object { -not $_.Passed }).Count -eq 0

# --- 8. 커밋 ---
$body = ''
if (Test-Path -LiteralPath $lastMessage) { $body = [System.IO.File]::ReadAllText($lastMessage, [System.Text.Encoding]::UTF8).Trim() }
$title = "${Wp}: 로컬 Codex 자동 실행"
$titleMatch = [regex]::Match($body, "(?m)^#\s*($Wp\s*:\s*.+)$")
if ($titleMatch.Success) {
    $title = $titleMatch.Groups[1].Value.Trim()
    $body = $body.Remove($titleMatch.Index, $titleMatch.Length).Trim()
}

Invoke-Native -File 'git' -Arguments @('-C', $worktree, 'add', '-A') | Out-Null
Invoke-Native -File 'git' -Arguments @('-C', $worktree, 'commit', '-m', $title, '-m', "codex exec 로컬 자동 실행 (scripts/codex/run-wp.ps1, 기준 origin/main $base)") -Quiet | Out-Null
Write-Note "커밋: $(Get-GitOutput -Repo $worktree -Arguments @('log', '-1', '--format=%h %s'))"

# --- 9. PR 본문과 Draft 여부 ---
$noDecision = [regex]::IsMatch($body, '(?m)결정 필요\s*[:：]?\s*\**\s*''?없음''?\s*\.?\s*$')
$hasDecisionSection = $body -match '결정 필요'
$draft = (-not $allPassed) -or (-not $body) -or ($codexExit -ne 0) -or ($hasDecisionSection -and -not $noDecision) -or (-not $hasDecisionSection)

$table = "| 검사 | 결과 |`n|---|---|`n"
foreach ($c in $checks) {
    $mark = '통과'
    if (-not $c.Passed) { $mark = "실패 (종료 코드 $($c.Code))" }
    $table += "| ``$($c.Name)`` | $mark |`n"
}
if (-not $frontendChanged) { $table += "| 프런트 검사 | frontend/ 변경 없음으로 실행 안 함 |`n" }

$reasons = @()
if ($codexExit -ne 0) { $reasons += "Codex 종료 코드 $codexExit" }
if (-not $allPassed) { $reasons += '로컬 검사 실패' }
if (-not $body) { $reasons += 'Codex 마지막 응답 없음' }
elseif (-not $hasDecisionSection) { $reasons += "PR 본문에 '결정 필요' 항목 없음" }
elseif (-not $noDecision) { $reasons += "'결정 필요' 질문 있음" }

$footer = @"

## 로컬 실행 기록 (run-wp.ps1)
- 기준: origin/main ``$base``, 브랜치 ``$branch``
- Codex sandbox: $(if ($Sandbox) { $Sandbox } else { 'full-auto (workspace-write, 네트워크 없음)' })
- sandbox 밖에서 다시 실행한 검사:

$table
"@
if ($reasons.Count -gt 0) { $footer += "`nDraft 사유: " + ($reasons -join ', ') + "`n" }
$footer += "`n자동 병합하지 않습니다. 검토 후 사람이 병합합니다(C1).`n"

$prBody = $body + "`n" + $footer
$prBodyFile = Join-Path $runDir 'pr-body.md'
[System.IO.File]::WriteAllText($prBodyFile, $prBody, (New-Object System.Text.UTF8Encoding($false)))

if ($NoPush) {
    Write-Step '-NoPush: push·PR을 하지 않았습니다.'
    Write-Note "PR 본문 초안: $prBodyFile"
    Write-Note "worktree: $worktree"
    exit 0
}

# --- 10. push와 PR ---
Write-Step "push: $branch"
Invoke-Native -File 'git' -Arguments @('-C', $worktree, 'push', '-u', 'origin', $branch) | Out-Null

$ghArgs = @('pr', 'create', '--repo', $script:RepoSlug, '--base', 'main', '--head', $branch, '--title', $title, '--body-file', $prBodyFile)
if ($draft) { $ghArgs += '--draft' }
Write-Step $(if ($draft) { 'Draft PR 만들기' } else { 'PR 만들기' })
$old = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
$prUrl = (& gh @ghArgs 2>&1 | Out-String).Trim()
$ghExit = $LASTEXITCODE
$ErrorActionPreference = $old
if ($ghExit -ne 0) {
    # The push-triggered GitHub workflow may have opened the Draft first.
    $old = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
    $existingPr = (& gh pr list --repo $script:RepoSlug --base main --head $branch --state open --json url --jq '.[0].url // empty' 2>$null | Out-String).Trim()
    $lookupExit = $LASTEXITCODE
    $ErrorActionPreference = $old
    if ($lookupExit -eq 0 -and $existingPr) {
        $prUrl = $existingPr
        Write-Note '같은 브랜치의 기존 PR을 재사용합니다. 본문은 실행 기록을 참고해 보완하세요.'
    } else {
        Stop-Run "PR 생성 실패: $prUrl (브랜치는 push됨)"
    }
}

Write-Host ''
Write-Host "완료: $prUrl" -ForegroundColor Green
if ($reasons.Count -gt 0) { Write-Note ('Draft 사유: ' + ($reasons -join ', ')) }
Write-Note "실행 기록: $runDir"
Write-Note "PR 병합 후 정리: git -C `"$repoRoot`" worktree remove `"$worktree`""

exit 0
