# ship 공통 절차

1. README·AGENTS·관련 문서를 읽고 요청 범위를 확인한다.
2. main과 분리된 작업 브랜치에서 변경을 완료한다. 이슈가 있으면 PR 본문에 연결한다.
3. `python3 automation/check_sensitive.py --base origin/main`으로 커밋할 경로를 확인한다.
   민감 파일은 제외하고 검토한 파일만 명시적으로 stage/commit한다.
4. work/pr-body.md에 목적·변경·실제 검증·남은 제약을 작성한다. work/는 Git 제외 대상이다.
5. `python3 automation/ship.py`는 로컬 검사만 한다. 네트워크로 base를 갱신하지만 원격 쓰기는 하지 않는다.
6. PR 게시 요청이 있으면 `--publish --title "..." --body-file work/pr-body.md`를 추가한다.
7. 도구는 로컬 검사 후 push·PR 생성 또는 기존 PR 확인·CI 결과 조회까지 수행한다.
8. 최종 PR URL과 PASS/FAIL/PENDING/ERROR/TIMEOUT, 미검증 사항을 보고한다.

검사: 민감 경로·깨끗한 작업 트리·Ruff·pytest·하네스 unittest·npm ci·lint·typecheck·build·Playwright.
GitHub CI에서 PostgreSQL과 Gitleaks도 검사한다. 로컬 경로 검사는 비밀값 내용 스캔을 대체하지 않는다.
필수 검사 이름은 automation/gates.py의 REQUIRED가 원천이다.
CI가 비어 있거나 필수 검사가 없으면 통과하지 않는다. 조회 실패·HEAD 변경·충돌도 통과하지 않는다.
자동 병합·배포·원격 DB 마이그레이션은 수행하지 않는다. 실패 시 이미 만든 PR은 유지하고 원인을 보고한다.
