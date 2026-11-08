# ship 준비와 사용

Python 3.12, Node.js 24, uv, git, gh가 필요하다. `gh auth login` 후 `gh auth status`를 확인한다.
frontend/에서 `npm ci`, `npx playwright install chromium`을 한 번 실행한다.
자격증명·개인 절대경로는 커밋하지 않는다. 현재 Codex 환경의 권한 설정은 해당 환경 정책을 따른다.

저장소 루트에서 Codex에 `$ship`을 요청한다. 스킬 검색 지원은 사용하는 클라이언트에 따라 다르다.
목록에 없으면 automation/ship.md를 읽고 명령으로 실행할 수 있다.
자동 설치되는 훅은 없다. 민감 파일 검사는 ship 게이트와 CI에서 수행한다.

```bash
python3 automation/check_sensitive.py
python3 automation/ship.py
# PR 게시 요청을 받은 경우:
python3 automation/ship.py --publish --title "feat: 변경 설명" --body-file work/pr-body.md
# 이미 존재하는 PR의 정확한 커밋만 검사:
python3 automation/pr_gate.py PR번호 커밋SHA --timeout 600
```

ship은 커밋된 변경과 깨끗한 작업 트리를 요구한다. base 갱신 후에 검증하고 force-push는 하지 않는다.
빌드/개발 도구가 추적 파일을 바꾸면 보고하고 멈춘다. 변경을 검토한 뒤 다시 실행한다.
Playwright는 3200/8200 포트와 전용 로컬 테스트 DB를 사용한다. 다른 프로세스를 임의로 종료하지 않는다.
검증 실패 시 push하지 않는다. push 이후 CI 실패 시에는 PR을 유지하고 실패를 보고한다.
검사 이름 변경 시 REQUIRED와 CI를 함께 수정한다. 15초 간격으로 최대 10분 조회한다.

이 단계의 완료는 PR·검사 결과 보고다. main 병합·배포는 사용자가 별도로 결정한다.

## CLI 접근이 제한된 Codex 환경

일부 클라우드 연결은 git push는 허용하지만 gh의 GitHub API 호출은 403으로 제한한다.
이 환경에서는 로컬 `ship.py` 검증은 실행할 수 있지만 `--publish`의 CLI 경로는 완료되지 않는다.
에이전트는 명시적인 PR 게시 요청이 있을 때 동일 검증 후 GitHub 커넥터로 PR 생성·CI 조회를 대신할 수 있다.
커넥터에서도 정확한 head SHA, 필수 검사 전부 성공, 충돌 없음이 확인되어야 한다.
확인할 수 없는 항목은 미확인으로 보고하며 통과로 표시하지 않는다.
