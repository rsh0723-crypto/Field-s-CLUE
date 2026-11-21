# Claude·Codex 동시 작업 규칙

Claude Code와 Codex(로컬 자동 실행)가 같은 저장소에서 동시에 작업한다.
같은 작업을 두 번 하거나, 같은 파일·DB 버전 번호를 동시에 바꿔 병합 때 꼬이는 일을 막기 위한 규칙이다.

## 1. 시작 전 확인 (모든 에이전트)

1. `git fetch origin --prune` 후 **최신 `origin/main`에서 브랜치를 만든다.** 오래된 브랜치를 이어 쓰지 않는다.
2. 열린 PR 목록을 확인한다. 같은 WP 번호나 같은 영역(아래 표)을 다루는 열린 PR이 있으면 시작하지 않고 사람에게 묻는다.
3. 작업을 시작하면 **가능한 빨리 PR(Draft 가능)을 연다.** 열린 PR이 "이 작업을 맡았다"는 표시다.
   - WP 작업이면 PR 제목을 `WP14: ...`처럼 WP 번호로 시작한다. Codex 실행 스크립트는 같은 WP 번호의 열린 PR이 있으면 실행하지 않는다.
   - WP가 아닌 작업은 제목에 영역을 적는다. 예: `feat(frontend): ...`, `feat(backend): 밭 구역 배치`.

## 2. 영역과 담당

| 영역 | 경로 | 기본 담당 | 비고 |
|---|---|---|---|
| 프런트엔드 화면·디자인 | `frontend/src/**`, `frontend/public/**`, Android 아이콘 | Claude | Codex WP가 화면을 바꿀 때는 PR에 이유를 적고, 열린 프런트엔드 PR과 겹치는지 확인 |
| 백엔드 WP | `backend/app/**` | Codex (`docs/codex-handoff.md` 순서) | Claude가 WP를 맡을 때는 제목에 WP 번호를 적은 PR을 먼저 연다 |
| DB 마이그레이션 | `backend/migrations/versions/**` | 먼저 PR을 연 쪽 | 아래 3항 |
| 자동화 | `.github/**`, `scripts/**` | 사람 확인 필수 | |

## 3. 같이 고치기 쉬운 파일

아래 파일은 여러 작업이 동시에 고친다. **줄 추가만 하고, 기존 줄의 순서·서식을 바꾸지 않는다.**

- `backend/app/main.py`: `include_router` 한 줄 추가
- `backend/migrations/env.py`: 모델 import 한 줄 추가
- `frontend/src/app/globals.css`: 새 스타일은 가능하면 컴포넌트별 `*.module.css`에 둔다
- `README.md`, `docs/architecture.md`, `docs/codex-handoff.md`: 해당 절에만 줄 추가

## 4. DB 마이그레이션 번호

- 새 마이그레이션은 `NNNN_이름.py`, `down_revision`은 **그 시점 main의 마지막 번호**다.
- 두 PR이 같은 번호를 쓰면 Alembic head가 두 개가 된다. `backend/tests/test_migration_heads.py`가 CI에서 이를 막는다.
- 먼저 병합된 PR이 번호를 가진다. 늦은 PR은 main을 받아 번호와 `down_revision`을 다음 번호로 바꾼다.

## 5. PR 겹침 경고

`PR file overlap` 워크플로가 PR마다 **다른 열린 PR과 같은 파일을 고치는지** 확인해 Actions 요약에 적는다.
겹침은 실패로 처리하지 않는다(경고). 겹치면 병합 순서를 PR 본문에 적고, 늦게 병합되는 쪽이 main을 받아 정리한다.

## 6. 여러 PR을 순서대로 올릴 때

한 작업을 여러 PR로 나눌 때(예: 프런트엔드 1→4단계)는 앞 PR 브랜치 위에 다음 PR을 쌓고 **PR 본문에 병합 순서를 적는다.**
사람이 앞 PR부터 병합한다. squash 병합 뒤 다음 PR에 충돌이 보이면 만든 에이전트가 main을 받아 정리한다.

## 7. 하지 않는 것

- 다른 에이전트의 브랜치에 push하거나 이력을 다시 쓰지 않는다.
- 자동 병합·배포·운영 DB 마이그레이션을 하지 않는다(C1).
- 열린 PR이 맡은 WP를 다른 브랜치에서 다시 구현하지 않는다.
