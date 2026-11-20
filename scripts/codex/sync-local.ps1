<#
.SYNOPSIS
  로컬 복사본을 GitHub main 최신 상태로 맞춘다.

.DESCRIPTION
  - Git 저장소면: 로컬 변경을 stash로 보관하고, origin/main을 받아 main으로 전환한 뒤 fast-forward만 한다.
    로컬 main이 원격과 갈라졌으면 덮어쓰지 않고 멈춘다.
  - Git 저장소가 아니면(파일만 복사·업로드된 폴더): 그 폴더는 건드리지 않고 옆에 새로 clone한다.
  - -Setup이면 uv sync와 npm ci로 의존성을 설치한다. DB 마이그레이션은 실행하지 않고 명령만 안내한다
    (.env의 DATABASE_URL이 원격 DB일 수 있기 때문).
  .env, data/local/, uploads/ 같은 Git 제외 파일은 지우거나 옮기지 않는다.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\codex\sync-local.ps1 -Path "C:\Users\rsh07\OneDrive\바탕 화면\01_AX\경진대회\Field-s-CLUE-asos-pr7" -Setup
#>
param(
    [Parameter(Mandatory)] [string]$Path,
    [switch]$Setup,
    [string]$CloneName = 'Field-s-CLUE'
)

. "$PSScriptRoot\_common.ps1"

if (-not (Test-Command 'git')) { Stop-Run 'git을 찾지 못했습니다.' }

$resolved = Resolve-Path -LiteralPath $Path -ErrorAction SilentlyContinue
if (-not $resolved) { Stop-Run "지정한 폴더가 없습니다: $Path" }
$Path = $resolved.ProviderPath

$top = Get-GitOutput -Repo $Path -Arguments @('rev-parse', '--show-toplevel')

if (-not $top) {
    Write-Step 'Git 저장소가 아닌 폴더입니다. 기존 폴더는 그대로 두고 새로 clone합니다.'
    $parent = Split-Path -Parent $Path
    $target = Join-Path $parent $CloneName
    if (Test-Path -LiteralPath $target) {
        Stop-Run "$target 가 이미 있습니다. -CloneName 으로 다른 이름을 지정하세요."
    }
    Invoke-Native -File 'git' -Arguments @('clone', "https://github.com/$script:RepoSlug.git", $target) | Out-Null
    $top = $target
    Write-Note "새 위치: $top"
    Write-Note "기존 폴더의 .env 등 개인 파일이 필요하면 직접 복사하세요(자동 복사하지 않음)."
} else {
    $top = $top -replace '/', '\'
    $null = Assert-GitRepo $top

    Write-Step '현재 상태 확인'
    $branch = Get-GitOutput -Repo $top -Arguments @('rev-parse', '--abbrev-ref', 'HEAD')
    $head = Get-GitOutput -Repo $top -Arguments @('rev-parse', '--short', 'HEAD')
    Write-Note "브랜치 $branch, 커밋 $head"

    $dirty = Get-GitOutput -Repo $top -Arguments @('status', '--porcelain')
    if ($dirty) {
        $stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
        $msg = "sync-local 보관 $stamp ($branch)"
        Write-Step "커밋하지 않은 변경을 stash로 보관합니다: $msg"
        Invoke-Native -File 'git' -Arguments @('-C', $top, 'stash', 'push', '--include-untracked', '-m', $msg) | Out-Null
        Write-Note '되돌리려면: git stash list 로 확인 후 git stash pop'
        Write-Note '(.gitignore 대상인 .env, data/local/ 등은 stash되지 않고 그대로 남습니다)'
    }

    Write-Step 'GitHub에서 최신 main 받기'
    Invoke-Native -File 'git' -Arguments @('-C', $top, 'fetch', 'origin', '--prune') | Out-Null

    $hasMain = Get-GitOutput -Repo $top -Arguments @('rev-parse', '--verify', '--quiet', 'refs/heads/main')
    if ($hasMain) {
        Invoke-Native -File 'git' -Arguments @('-C', $top, 'switch', 'main') | Out-Null
        $code = Invoke-Native -File 'git' -Arguments @('-C', $top, 'merge', '--ff-only', 'origin/main') -AllowFail
        if ($code -ne 0) {
            Stop-Run '로컬 main에 원격에 없는 커밋이 있어 fast-forward할 수 없습니다. git log origin/main..main 으로 확인하세요. 덮어쓰지 않았습니다.'
        }
    } else {
        Invoke-Native -File 'git' -Arguments @('-C', $top, 'switch', '-c', 'main', '--track', 'origin/main') | Out-Null
    }

    if ($branch -and $branch -ne 'main' -and $branch -ne 'HEAD') {
        $merged = Get-GitOutput -Repo $top -Arguments @('branch', '--merged', 'origin/main', '--list', $branch)
        if ($merged) {
            Write-Note "이전 브랜치 $branch 는 main에 이미 병합되어 있습니다. 필요 없으면: git branch -d $branch"
        } else {
            Write-Warn "이전 브랜치 $branch 에 main에 없는 커밋이 있습니다. 브랜치는 지우지 않았습니다."
        }
    }
}

$now = Get-GitOutput -Repo $top -Arguments @('log', '-1', '--format=%h %ci %s')
Write-Step "최신 상태: $now"

if ($Setup) {
    Write-Step '백엔드 의존성 설치 (uv sync --frozen)'
    Invoke-Uv -Arguments @('sync', '--project', 'backend', '--frozen') -WorkingDirectory $top | Out-Null
    Write-Step '프런트엔드 의존성 설치 (npm ci)'
    Invoke-Native -File (Get-NpmFile) -Arguments @('ci') -WorkingDirectory (Join-Path $top 'frontend') | Out-Null
}

Write-Host ''
Write-Host '다음 단계' -ForegroundColor Green
Write-Note '로컬 DB에 새 테이블이 필요하면(로컬 SQLite일 때만) 직접 실행:'
Write-Note '  py -3 -m uv run --directory backend alembic upgrade head'
Write-Note 'Codex 자동 실행: scripts\codex\run-wp.ps1 -Wp WP12   (docs\local-automation.md 참고)'
