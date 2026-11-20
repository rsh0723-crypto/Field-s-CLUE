# 공통 함수. 다른 스크립트에서 dot-source(. "$PSScriptRoot\_common.ps1")로 불러온다.
# Windows PowerShell 5.1과 PowerShell 7 모두에서 동작하도록 &&, 삼항 연산자 등을 쓰지 않는다.

Set-StrictMode -Version 2.0
$ErrorActionPreference = 'Stop'

$script:RepoSlug = 'rsh0723-crypto/Field-s-CLUE'

# 한국어 경로·출력이 깨지지 않게 콘솔과 파이프 인코딩을 UTF-8로 맞춘다.
try {
    $utf8 = New-Object System.Text.UTF8Encoding($false)
    [Console]::OutputEncoding = $utf8
    $global:OutputEncoding = $utf8
} catch { }

function Write-Step([string]$Message) {
    Write-Host ''
    Write-Host "==> $Message" -ForegroundColor Cyan
}

function Write-Note([string]$Message) {
    Write-Host "    $Message"
}

function Write-Warn([string]$Message) {
    Write-Host "[주의] $Message" -ForegroundColor Yellow
}

function Stop-Run([string]$Message) {
    Write-Host "[중단] $Message" -ForegroundColor Red
    exit 1
}

# 이미 끝났거나 아직 실행할 수 없는 작업: 실패가 아니라 건너뜀(종료 코드 2). 큐는 다음 WP로 넘어간다.
function Skip-Run([string]$Message) {
    Write-Host "[건너뜀] $Message" -ForegroundColor Yellow
    exit 2
}

function Test-Command([string]$Name) {
    return [bool](Get-Command $Name -ErrorAction SilentlyContinue)
}

# 외부 명령을 실행하고 종료 코드를 확인한다. -AllowFail이면 코드만 돌려준다.
function Invoke-Native {
    param(
        [Parameter(Mandatory)] [string]$File,
        [string[]]$Arguments = @(),
        [string]$WorkingDirectory = $null,
        [switch]$AllowFail,
        [switch]$Quiet
    )
    $old = Get-Location
    # Windows PowerShell 5.1은 Stop 상태에서 stderr 출력을 오류로 보고 중단하므로 이 범위만 Continue로 둔다.
    $ErrorActionPreference = 'Continue'
    try {
        if ($WorkingDirectory) { Set-Location -LiteralPath $WorkingDirectory }
        # 출력이 함수 반환값에 섞이지 않게 화면으로만 보낸다.
        if ($Quiet) {
            & $File @Arguments 2>&1 | Out-Null
        } else {
            # stderr 줄은 빨간 오류 대신 일반 텍스트로 보여 준다(git은 정상 진행 메시지도 stderr로 쓴다).
            & $File @Arguments 2>&1 | ForEach-Object {
                if ($_ -is [System.Management.Automation.ErrorRecord]) {
                    $text = $_.Exception.Message
                    if ($text -eq 'System.Management.Automation.RemoteException') { $text = '' }
                    $text
                } else { "$_" }
            } | Out-Host
        }
        $code = $LASTEXITCODE
    } finally {
        Set-Location $old
    }
    if (-not $AllowFail -and $code -ne 0) {
        Stop-Run "$File $($Arguments -join ' ') 실패 (종료 코드 $code)"
    }
    return $code
}

# git 출력 한 줄(또는 여러 줄)을 문자열로 받는다.
function Get-GitOutput {
    param([Parameter(Mandatory)] [string]$Repo, [Parameter(Mandatory)] [string[]]$Arguments)
    $ErrorActionPreference = 'Continue'
    $out = & git -C $Repo @Arguments 2>$null
    if ($LASTEXITCODE -ne 0) { return $null }
    return (($out | Out-String).Trim())
}

# uv 실행 방법: uv가 PATH에 있으면 uv, 없으면 py -3 -m uv (development.md의 Windows 방식).
function Get-UvCommand {
    if (Test-Command 'uv') { return @{ File = 'uv'; Prefix = @() } }
    if (Test-Command 'py') { return @{ File = 'py'; Prefix = @('-3', '-m', 'uv') } }
    Stop-Run 'uv를 찾지 못했습니다. https://docs.astral.sh/uv/ 에서 설치하거나 py -3 -m pip install uv 를 실행하세요.'
}

function Invoke-Uv {
    param([string[]]$Arguments, [string]$WorkingDirectory, [switch]$AllowFail)
    $uv = Get-UvCommand
    return Invoke-Native -File $uv.File -Arguments ($uv.Prefix + $Arguments) -WorkingDirectory $WorkingDirectory -AllowFail:$AllowFail
}

# npm은 PowerShell 실행 정책 문제를 피하려고 npm.cmd를 우선 쓴다.
function Get-NpmFile {
    if (Test-Command 'npm.cmd') { return 'npm.cmd' }
    if (Test-Command 'npm') { return 'npm' }
    Stop-Run 'npm을 찾지 못했습니다. Node.js 24를 설치하세요.'
}

# codex도 같은 이유로 codex.cmd를 우선 쓴다(Start-Process로 표준입력을 넘기기 위해).
function Get-CodexFile {
    $cmd = Get-Command 'codex.cmd' -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    $cmd = Get-Command 'codex' -ErrorAction SilentlyContinue
    if ($cmd -and $cmd.Source -notlike '*.ps1') { return $cmd.Source }
    if ($cmd) {
        $sibling = [System.IO.Path]::ChangeExtension($cmd.Source, '.cmd')
        if (Test-Path -LiteralPath $sibling) { return $sibling }
    }
    Stop-Run 'Codex CLI를 찾지 못했습니다. npm.cmd install -g @openai/codex 후 codex login 을 실행하세요.'
}

function Assert-GitRepo([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path)) { Stop-Run "폴더가 없습니다: $Path" }
    $top = Get-GitOutput -Repo $Path -Arguments @('rev-parse', '--show-toplevel')
    if (-not $top) { Stop-Run "Git 저장소가 아닙니다: $Path (sync-local.ps1 로 먼저 맞추세요)" }
    $remote = Get-GitOutput -Repo $Path -Arguments @('remote', 'get-url', 'origin')
    if (-not $remote -or $remote -notmatch '(?i)field-s-clue') {
        Stop-Run "origin이 $script:RepoSlug 가 아닙니다: $remote"
    }
    return $top
}

# 저장소 기준으로 커밋하면 안 되는 경로(AGENTS.md '데이터와 보안').
$script:ForbiddenPathPatterns = @(
    '(^|/)\.env$',
    '(^|/)\.env\.(?!example$)[^/]+$',
    '^data/local/',
    '(^|/)uploads/',
    '(^|/)backups/',
    '\.sqlite3?$',
    '\.db$',
    '(^|/)\.codex/config\.toml$'
)

function Get-ForbiddenPaths([string[]]$Paths) {
    $hits = @()
    foreach ($p in $Paths) {
        $norm = $p -replace '\\', '/'
        foreach ($pattern in $script:ForbiddenPathPatterns) {
            if ($norm -match $pattern) { $hits += $norm; break }
        }
    }
    return $hits
}
