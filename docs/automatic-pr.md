# 브랜치 push 후 Draft PR 자동 생성

클라우드에서 Git push는 가능하지만 GitHub API 요청이 프록시에서 403으로 거절될 수 있다.
`.github/workflows/auto-pr.yml`은 **GitHub runner에서** 저장소 기본 `GITHUB_TOKEN`으로 PR을 만든다.
클라우드 API 차단·인증을 해제하는 기능이 아니며 개인 토큰·추가 Secret은 필요 없다.

## 처음 한 번 설정

저장소 GitHub → Settings → Actions → General → Workflow permissions에서
**Allow GitHub Actions to create and approve pull requests**를 체크하고 Save한다.
이 설정 이름에 approve가 있지만 워크플로는 승인·병합 API를 호출하지 않는다.
워크플로의 권한은 contents:read와 pull-requests:write로 제한한다.
기본 Workflow permissions를 전체 쓰기 권한으로 바꿀 필요는 없다.
조직 정책으로 설정이 잠겨 있으면 저장소/조직 관리자가 허용해야 한다.

이 워크플로를 추가한 작업 브랜치의 첫 push에서도 실행될 수 있다.
설정이 꺼져 첫 실행이 실패하면 허용·저장 후 Actions → Automatic Draft PR → 해당 실행
→ Re-run failed jobs로 다시 실행한다. main 반영 이후 다음 작업 브랜치에도 적용된다.

## 동작

- 같은 저장소의 `feat/…`, `fix/…`, `chore/…`, `codex/…` push에 실행한다.
- 기본 대상은 main이다. main push·태그·브랜치 삭제에는 PR을 만들지 않는다.
- 변경 파일이 없으면 건너뛴다. 같은 head/base의 열린 PR이 있으면 URL만 안내하고 본문·상태를 유지한다.
- PR이 없으면 최신 커밋 제목과 커밋 목록, 검사·사람 검토 안내로 **Draft PR**을 만든다.
- 같은 브랜치의 작업을 직렬화하고 생성 경쟁이 나면 기존 PR을 다시 확인한다.
- checkout은 인증을 남기지 않는다. 포크의 PR 이벤트나 `pull_request_target`으로 실행하지 않는다.
- 로컬 `run-wp.ps1`도 PR 생성 경쟁 후 기존 PR을 재확인한다. 상세 검사 기록은 로컬 실행 폴더에서 보완한다.

## CI와 검토

GitHub 기본 토큰으로 생성한 PR의 이벤트는 다른 워크플로를 시작하지 않을 수 있다.
따라서 Project CI는 위 작업 브랜치 **push에서도** 백엔드·프런트·비밀값 검사를 실행한다.
자동 PR 생성은 검사 통과나 Claude 검토 완료를 뜻하지 않는다.

1. PR/Actions에서 해당 최신 커밋의 Project CI 결과를 확인한다.
2. PR 본문에 변경 목적·검증 결과·남은 결정을 보완한다.
3. 사람이 Ready for review를 누르면 해당 C4 경로에 Claude PR Review가 실행된다.
4. 사람의 최종 검토 후 병합한다(C1). 자동 병합·배포·운영 DB 변경은 하지 않는다.

일반 사용자 push가 PR synchronize 이벤트도 만들면 CI가 두 번 실행될 수 있다.
자동 PR 신뢰성 확보를 우선하며 이벤트 중복 최적화는 후속이다.

## 확인과 실패

- Actions → Automatic Draft PR에서 성공 여부와 생성/기존 PR URL을 확인한다.
- 권한 오류면 위 체크와 저장소/조직 정책을 확인한다. 개인 토큰을 채팅에 보내지 않는다.
- Actions 자체가 비활성화되어 있으면 워크플로가 실행되지 않는다.
- push가 실패했거나 워크플로가 main에 반영되기 전 옛 브랜치에는 자동 적용을 보장하지 않는다.
- GitHub Actions 실제 실행은 클라우드 API 접근 없이 조회하지 못할 수 있다.
  로컬 단위 테스트 통과를 실제 GitHub PR 생성 성공으로 보고하지 않는다.

## 검사

`uv run --project backend ruff check backend scripts/github`와
`uv run --project backend pytest backend/tests/test_automatic_pr.py`를 실행한다.
가짜 gh 응답으로 생성·중복·경쟁·권한 실패·변경 없음·시간 초과를 검증한다.
실제 Actions·저장소 설정과 Windows PowerShell 래퍼 실행은 별도 확인 대상이다.
