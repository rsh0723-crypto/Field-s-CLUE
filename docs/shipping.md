# “올려줘” 업로드 작업

Codex에서 “올려줘”라고 요청하면 `.agents/skills/ship/SKILL.md`와 AGENTS.md에 따라
변경 검토 → 민감 파일 검사 → 관련 수정 → 로컬 검사 → 커밋 → 작업 브랜치 푸시 → PR 생성/갱신을 수행한다.
매 단계 같은 허가를 다시 묻지 않는다. 사용자 변경·별도 ASOS worktree·로컬 기록을 보존한다.

## 처음 한 번 필요한 조건

- Git push와 GitHub API는 별개다. Git이 성공해도 `gh pr`이 된다고 가정하지 않는다.
- 환경 네트워크가 github.com과 **api.github.com**을 허용해야 PR 조회·생성·병합이 가능하다.
  현재 허용 목록을 대체하지 말고 필요한 도메인만 추가한다.
- GitHub CLI `gh`가 있고 해당 저장소의 PR 작성 권한이 필요하다.
  플랫폼 인증을 먼저 사용하고 실제 API를 시험한 뒤 부족한 권한만 요청한다.
- Windows에서 별도 CLI 로그인이 필요하다고 확인된 경우 `gh auth login`의 브라우저 로그인으로
  연결한다. 토큰을 채팅에 붙여 넣거나 저장소에 저장하지 않는다.
- 이 조건이 막히면 스크립트는 완료한 커밋/푸시와 미완료 PR을 구분해 종료한다.

## 로컬에서 실행하는 도구

에이전트는 diff를 검토한 경로와 PR 설명을 준비해 실행한다. 사용자가 매번 명령을 외울 필요는 없다.
직접 실행할 경우 Python 3.12+, uv, Node.js 24, npm, gh가 필요하다.

```powershell
py -3 scripts/ship.py --title "feat: 변경 요약" --body-file "C:\Temp\pr-body.md" --paths backend/app/수정파일.py docs/관련문서.md
```

- PR 설명 파일은 체크아웃 밖에 둔다. 실제 줄바꿈을 보존해 `gh --body-file`로 전달한다.
- `--paths`는 검토한 경로만 추가한다. 생략하면 기존 stage만 사용한다.
- stage하지 않은 다른 소스나 untracked 파일이 남으면 중단하며 삭제·stash·reset하지 않는다.
- main 또는 detached HEAD에서는 검증 후 새 ship 브랜치를 만들어 커밋한다.
- frozen 설치, Ruff, 전체 backend 테스트, 프런트 lint/typecheck/build를 실행한다.
- 테스트·빌드 중 index/HEAD/소스가 바뀌면 업로드하지 않는다. Next의 알려진 생성 import 전환만 원래 stage 내용으로 복원한다.
- `.env`, 개인/수집 data, 백업, DB, 큰 파일, 일반적인 토큰 패턴, 값이 채워진 env example을 검사한다.
  패턴 기반 검사이므로 수동 diff 검토를 대체하거나 모든 비밀값 탐지를 보장하지 않는다.
- 새 커밋의 이력도 검사해, 같은 브랜치에서 비밀 파일을 추가했다 지운 경우도 차단한다.
- 강제 푸시, 다른 worktree 초기화, DB 마이그레이션, 배포는 수행하지 않는다.
- 실패 후 재실행은 이미 푸시한 커밋을 재사용하고 기존 PR을 조회해 중복 생성을 피한다.

## 병합은 별도 요청

“올려줘”는 PR까지다. 사용자가 “병합까지 해줘”라고 명시했을 때만 `--merge`를 추가한다.
`backend`, `frontend`, `secrets` 세 CI가 정확한 PR head SHA에서 모두 성공해야 한다.
0개·누락·대기·실패·건너뜀은 성공으로 간주하지 않는다. 다른 검사 실패·대기도 중단한다.
Draft 해제와 squash 병합은 이 조건을 만족한 뒤 실행한다. `--admin`, 규칙 우회, 강제 푸시는 사용하지 않는다.
병합 API 후 실제 MERGED 상태를 다시 확인한다. 대기열이면 완료로 보고하지 않는다.
CI 진행 중이면 기다렸다가 같은 요청을 재개한다. 배포와 환경 게시 권한은 포함하지 않는다.

## CI

`.github/workflows/ci.yml`은 push·PR에서 세 검사를 실행하도록 정의한다.
외부 공공 API 키나 사용자 DB 없이 합성 자료로 테스트한다. contents 권한은 read다.
스크립트와 YAML 추가 자체가 GitHub Actions 실행·성공이나 branch protection 설정을 의미하지 않는다.
실제 실행 후 검사 이름을 확인해 main 보호 규칙에 연결한다.

## 현재 외부 제약

이 클라우드 환경에서는 Git 원격 읽기/쓰기는 성공했지만 api.github.com 요청은 Forbidden을 반환했다.
설정 초안 읽기도 실패해 알 수 없는 네트워크 허용 목록을 교체하지 않았다.
PR 생성·Draft 해제·GitHub 병합의 자동 실행은 해당 접근을 복구한 뒤 재검증해야 한다.
