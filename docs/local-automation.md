# 로컬 Codex 자동 실행

개발 PC(Windows)의 Codex CLI로 [codex-handoff.md](codex-handoff.md)의 작업 패키지(WP)를 하나씩 실행하고 PR까지 만든다.
병합·배포·운영 DB 마이그레이션은 하지 않는다(C1). 검토와 병합은 사람이 한다.

## 흐름

```text
origin/main ──▶ worktree + 브랜치 codex/<wp>-auto   (현재 작업 폴더는 건드리지 않음)
             ──▶ 의존성 설치 (uv sync --frozen, npm ci)  ← 네트워크는 여기서만
             ──▶ codex exec --full-auto                 ← 네트워크 없는 sandbox, 코드 수정과 검사만
             ──▶ 금지 경로 검사 (.env, data/local/, uploads/ …) → 걸리면 멈춤
             ──▶ 검사 다시 실행 (ruff, pytest, 프런트 변경 시 lint·typecheck·build)
             ──▶ 커밋 → push → PR  (검사 실패·결정 필요·응답 없음이면 Draft)
```

Codex는 커밋·push·PR을 하지 않는다. 스크립트가 금지 경로를 확인한 뒤에 한다.
worktree에는 `.env`를 복사하지 않는다(C3). 실제 키가 필요한 `live` 시험은 사람이 직접 실행한다.

## 처음 한 번: 준비

1. 도구 설치와 로그인 (PowerShell)

   ```powershell
   winget install GitHub.cli
   gh auth login
   npm.cmd install -g @openai/codex
   codex login
   ```

   uv와 Node.js 24는 [development.md](development.md#설치와-실행)와 같다.

2. 기존 로컬 복사본을 최신 main으로 맞추기

   예전 복사본(예: PR #7 시점 폴더)에는 아래 스크립트가 아직 없으므로 처음 한 번은 git 명령으로 맞춘다.
   커밋하지 않은 변경은 stash로 보관되고 `.env`·`data/local/` 같은 Git 제외 파일은 그대로 남는다.

   ```powershell
   cd "C:\Users\<사용자>\OneDrive\바탕 화면\01_AX\경진대회\Field-s-CLUE-asos-pr7"
   git status                      # 저장소인지, 어떤 변경이 있는지 확인
   git stash push --include-untracked -m "sync 전 보관"   # 변경이 있을 때만
   git fetch origin --prune
   git switch main
   git merge --ff-only origin/main
   ```

   `git status`가 "not a git repository"라면 파일만 복사된 폴더다. 그 폴더는 두고 새로 clone한다.

   ```powershell
   cd "C:\Users\<사용자>\OneDrive\바탕 화면\01_AX\경진대회"
   git clone https://github.com/rsh0723-crypto/Field-s-CLUE.git Field-s-CLUE
   ```

   이후에는 스크립트로 같은 작업을 한다.

   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\codex\sync-local.ps1 -Path . -Setup
   ```

## 실행

저장소 루트에서:

```powershell
# 확인만 (worktree·Codex·PR 없음). 프롬프트 파일 경로를 알려 준다.
powershell -ExecutionPolicy Bypass -File scripts\codex\run-wp.ps1 -Wp WP12 -DryRun

# WP 하나 실행 → PR
powershell -ExecutionPolicy Bypass -File scripts\codex\run-wp.ps1 -Wp WP12

# 서로 의존하지 않는 WP를 차례로 (기본: WP12, WP13, WP15, WP16, WP17)
powershell -ExecutionPolicy Bypass -File scripts\codex\run-queue.ps1
```

| 옵션 | 뜻 |
|---|---|
| `-DryRun` | 문서·선행 조건·중복만 확인하고 멈춤 |
| `-NoPush` | 커밋까지만 하고 PR 본문 초안 파일만 남김 |
| `-Model <이름>` | Codex 모델 지정 (기본은 Codex 설정) |
| `-TimeoutMinutes 90` | 시간 초과 시 Codex를 멈추고 Draft PR |
| `-WorktreeRoot <폴더>` | 기본 `%USERPROFILE%\fields-clue-worktrees` (OneDrive·한글 경로를 피함) |
| `-Sandbox workspace-write` | `--full-auto` 대신 sandbox를 직접 지정 |
| `-AllowLocked` | 🔒 작업을 강제로 실행 (결정이 끝났는데 문서 표기를 못 바꿨을 때만) |

실행 기록(프롬프트, Codex 마지막 응답, PR 본문)은 `<WorktreeRoot>\_runs\<wp>-<시각>\`에 남는다.

## 스크립트가 멈추는 경우

- `codex-handoff.md`에 해당 WP 절이 없거나 '완료 기록' 표에 있음
- 🔒 작업, 또는 제목의 `WPnn 필요` 선행 작업이 main에 병합되지 않음 (예: WP14는 WP13 병합 후)
- 같은 브랜치·worktree가 이미 있음 (중복 실행 방지)
- Codex가 파일을 바꾸지 않음
- 금지 경로가 바뀜 → 커밋·push하지 않음

## PR 이후

1. PR의 '결정 필요'에 답하고, 결정한 항목은 `codex-handoff.md` 표를 '확정'으로 고친다.
2. CI와 Claude 1차 검토(C4 경로)를 확인하고 사람이 병합한다.
3. 병합한 WP는 `codex-handoff.md`의 '완료 기록' 표에 PR 번호를 추가한다.
4. worktree 정리: `git worktree remove "%USERPROFILE%\fields-clue-worktrees\wp12"`

## 예약 실행 (선택)

Windows 작업 스케줄러로 밤에 큐를 돌릴 수 있다. PC가 켜져 있고 Codex·gh 로그인이 유지되어야 한다.
결과는 모두 PR로만 남고 병합되지 않는다.

```powershell
$repo = "C:\경로\Field-s-CLUE"
$action = New-ScheduledTaskAction -Execute "powershell.exe" `
  -Argument "-ExecutionPolicy Bypass -File `"$repo\scripts\codex\run-queue.ps1`"" -WorkingDirectory $repo
$trigger = New-ScheduledTaskTrigger -Daily -At 1am
Register-ScheduledTask -TaskName "FieldsClue-Codex-Queue" -Action $action -Trigger $trigger
```

같은 WP는 브랜치가 이미 있으면 다시 실행되지 않으므로, 병합 전 반복 실행해도 중복 PR이 생기지 않는다.

## 알려진 제한

- Windows 기본 sandbox에서 Codex가 검사 명령을 실행하지 못하면 WSL에서 같은 스크립트를 `pwsh`로 실행하거나
  `-Sandbox`를 바꿔 시험한다. `danger-full-access`는 권하지 않는다.
- 브라우저(Playwright) 검사와 Android 에뮬레이터 확인은 자동 실행에 포함되지 않는다.


## 2026-11-20 로컬 준비 점검

- main `193eeea`에는 이 스크립트와 WP12 이후 목록이 없다. PR #31이 병합되기 전에는
  `run-wp.ps1`이 읽는 `origin/main`에서 WP12를 찾을 수 없다. 브랜치에 파일이 있다고 무인 실행 준비가 끝난 것은 아니다.
- 이번 WP12는 PR #31 기준 별도 브랜치에서 대화형 에이전트가 구현했다. 큐나 예약 실행을 실행했다는 뜻이 아니다.
- Windows에서 `uv`가 PATH에 없어도 `py -3 -m uv`가 작동할 수 있다. Python 3.12와 Node 24를 실제 확인했다.
- 이 PC의 현재 세션에서는 `gh`를 찾지 못했다. 대화형 작업은 GitHub 커넥터를 사용하지만,
  무인 스크립트는 여전히 `gh` 설치·로그인이 필요하다. 토큰을 채팅에 붙이지 않는다.
- Codex 실행 파일은 발견됐으나 CLI 로그인과 Windows 무인 실행은 별도 검증이 필요하다.
- 제한된 도구 환경에서는 uv 캐시 접근 또는 npm 다운로드가 차단될 수 있다. 설치 실패를 검사 통과로 처리하지 않는다.
