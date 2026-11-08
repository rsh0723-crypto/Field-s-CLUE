# 개발 순서와 GitHub 설정

## 단계
1. 기본 토대(완료): 문서, 에이전트 지침, Git 제외·줄바꿈, 환경변수 예시.
2. 실행 뼈대(완료): backend/ FastAPI와 frontend/ Next.js, 버전·의존성 고정, 설치·실행 문서.
3. 첫 기능(완료): 합성 데이터 기반 밭·기록과 상태 저장, 의미 있는 테스트.
4. CI(완료): 로컬과 동일한 린트·타입 검사·테스트·빌드, 비밀값 검사.
5. ship(완료): 공통 명세와 Codex 진입점, 민감 파일·PR 검사. 먼저 PR 생성과 CI 보고까지.
6. 외부 API, 규칙·검색 평가, 배포·알림을 순차 연결.

완료되지 않은 단계를 사용 가능하다고 안내하지 않는다.
LUMI의 ship은 자동 병합·배포까지 포함하므로 그대로 복사하지 않는다.

## GitHub 화면에서 설정
- Settings → General → Pull Requests: squash merging 사용, 병합한 브랜치 자동 삭제.
- Settings → Actions → General: 기본 Workflow permissions는 읽기 권한.
- Secrets and variables → Actions: CI가 실제로 키를 필요로 할 때 등록. 기본 테스트는 키 없이 동작하도록 한다.
- Rules → Rulesets: 사용 가능한 요금제에서 main의 PR·필수 검사와 강제 푸시·삭제 제한 설정.
  현재 비공개 저장소의 규칙 조회는 요금제 제한을 반환했다. 활성화 여부를 추정하지 않는다.
- 필수 검사 이름은 실제 CI가 한 번 실행된 뒤 맞춘다.

위 항목은 설정 안내이며 이 문서 추가가 GitHub Settings를 변경하지는 않는다.

## Git 흐름
작업 브랜치 → PR → 검증 결과 확인 → 검토 → squash 병합.
브랜치 이름은 chore/project-foundation처럼 단순하게 시작한다.
PR에는 문제·변경 내용·실제 수행한 검증·미정 사항을 남긴다.

## 설치와 실행

Python 3.12, Node.js 24, [uv](https://docs.astral.sh/uv/getting-started/installation/)가 필요하다.
명령은 저장소 루트에서 시작한다. API 키 없이 실행할 수 있다. 기본 DB는 로컬 SQLite이며 아래 초기화가 필요하다.

먼저 의존성을 설치한다.

```bash
uv sync --project backend --frozen
cd frontend
npm ci
```

저장소 루트에서 초기 DB를 준비한다. 이 명령은 기존 DB를 삭제하지 않고 새 마이그레이션만 적용한다.

```bash
uv run --directory backend alembic upgrade head
```

터미널 1에서 저장소 루트를 기준으로 서버를 실행한다.

```bash
uv run --directory backend uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

터미널 2에서 화면을 실행한다.

```bash
cd frontend
npm run dev
```

브라우저에서 http://localhost:3000 을 열면 '서비스 서버와 연결되었어요'가 표시된다.
API 문서는 http://localhost:8000/docs, 상태 응답은 http://localhost:8000/health 에서 확인한다.
서버를 끄면 연결 실패 안내가 표시되며, 서버를 켜고 '다시 확인'을 누르면 재연결된다.
확인 요청의 대기 제한은 5초다. `/health`는 서버 생존 여부만 뜻하며 DB·외부 API 상태를 보장하지 않는다.

## 환경변수

- 서버: 루트 .env.example을 루트 .env로 복사한다. 서버는 이 경로를 명시적으로 읽는다.
  /health 실행에는 복사나 키 입력이 필요 없다. 공공 API 키는 아직 사용하지 않는다. DATABASE_URL이 비어 있으면 로컬 SQLite를 사용한다.
- 화면: frontend/.env.example을 frontend/.env.local로 복사한다.
  기본 API 주소는 http://localhost:8000 이다. Next.js는 루트 .env를 읽지 않는다.
- 포트를 바꾸거나 휴대폰으로 접속할 때 NEXT_PUBLIC_API_BASE_URL을 **브라우저에서 접근 가능한 서버 주소**로 바꾼다.
  localhost는 접속한 기기 자신이다. 서버의 CORS_ORIGINS에도 화면의 정확한 origin을 JSON 배열로 추가한다.
- NEXT_PUBLIC_ 값은 빌드 때 브라우저 코드에 포함된다. 비밀키를 넣지 않고 변경 후 재시작·재빌드한다.
- CORS는 인증이나 방화벽이 아니다. 외부 공개 전 인증·HTTPS·접근 제한을 별도로 구성한다.
- .gitignore는 이미 추적된 파일이나 유출된 키를 제거하지 않는다.
- 실농가 파일은 data/local/, uploads/, backups/에 두고 테스트에는 합성 데이터를 쓴다.

## 검증 명령

저장소 루트:

```bash
uv run --project backend ruff check backend
uv run --project backend pytest backend/tests
```

frontend/ 안에서:

```bash
npm run lint
npm run typecheck
npm run build
```

프로덕션 빌드 후 `npm start`로 화면을 실행할 수도 있다. 백엔드는 별도로 실행해야 한다.
백엔드 테스트는 API·CORS, 초기 마이그레이션 반복, 밭별 기록 분리, 상태 이력, 오래된 버전의 충돌, 앱 재시작 후 저장 유지, 잘못된 입력을 확인한다.
프런트 연결 성공·실패·재시도·모바일 화면은 실행 중인 두 서버를 브라우저에서 확인한다.
CI는 .github/workflows/ci.yml에 있다. ship은 automation/README.md를 따른다. 설치형 PWA·서비스워커·푸시 알림도 후속 단계다.

## 밭·기록·상태 저장

화면에서 밭 이름·정식일·연작 여부를 입력한 뒤 밭을 선택한다.
날짜·물주기/비료/방제/증상 관찰/기타·내용·상태를 저장하고,
각 기록 아래 했어요/나중에/모르겠어요로 상태를 변경한다.
입력은 구조화된 직접 기록이며 AI 추출이나 위험 판단을 수행하지 않는다.
새로고침·서버 재시작 후에도 DB에 유지된다. 상태 변경은 버전 검증으로 덮어쓰기를 방지하고 이력을 남긴다.
증상 관찰은 확정 진단을 뜻하지 않는다. 지도·정확한 좌표·사진은 이번 범위에 없다.

## DB 모드와 PostgreSQL / Supabase

- 기본: 루트 기준 data/local/fields-clue.sqlite3. Git 제외 대상이다.
- PostgreSQL: 루트 .env의 DATABASE_URL에 서버 전용 psycopg 연결 URL을 설정한다.
  예시 형식은 `postgresql+psycopg://USER:PASSWORD@HOST:5432/DB?sslmode=require`이며 실제 값은 커밋하지 않는다.
- 먼저 **전용 개발 DB**를 만들고 설정한 뒤 `uv run --directory backend alembic upgrade head`를 명시적으로 실행한다.
  앱 시작은 원격 DB를 자동으로 변경하지 않는다. schema 변경은 새 Alembic revision으로 추가한다.
- Supabase에서는 서버 전용 직접 연결 또는 session pooler를 사용한다. anon 키나 브라우저 DB 연결을 사용하지 않는다.
  초기 PostgreSQL 마이그레이션은 세 데이터 테이블에 RLS를 켜고 공개 정책을 만들지 않는다.
  서버 DB 계정에는 적절한 소유권/권한이 필요하다. 실제 Supabase 계정 연결은 아직 검증하지 않았다.
- 테스트는 기본적으로 임시 SQLite를 사용한다. TEST_DATABASE_URL을 지정할 때는 **폐기 가능한 테스트 DB만** 사용한다.
  테스트가 테이블과 합성 데이터를 생성하므로 운영 DB를 지정하지 않는다.
- 현재는 인증이 없는 단일 사용자 로컬 데모다. 127.0.0.1에서 실행하고 실제 농가 데이터를 입력하지 않는다.
  사용자·농가별 접근 통제와 로그인 구현 전에는 인터넷에 공개하지 않는다.
- 초기화 실패 후에는 연결 설정을 확인한다. DATABASE_URL이나 키 값을 로그·이슈에 붙이지 않는다.

## GitHub Actions (4단계)

PR과 main push에서 backend-sqlite, backend-postgres, frontend, secrets 검사를 실행한다.
PostgreSQL 검사는 CI의 폐기 가능한 PostgreSQL 17 서비스만 사용하며 Supabase 비밀값은 필요 없다.
Gitleaks 8.30.1이 전체 커밋 이력을 검사하고 발견 내용을 가린다.
프런트 검사는 lint/typecheck/build 뒤 Playwright로 밭→기록→상태→새로고침을 확인한다.

로컬 브라우저 검사 (frontend/):

```bash
npx playwright install chromium
npm run test:e2e
```

uv도 PATH에 있어야 한다. 테스트가 자체적으로 8200/3200 서버를 시작하고 종료한다.
전용 data/local/e2e.sqlite3에 합성 데이터를 기록한다. 운영 DB는 사용하지 않는다.
설치된 Chromium 사용 시 PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH로 경로를 지정할 수 있다.
필수 검사 강제는 별도 GitHub Rules 설정이며, 워크플로 추가만으로 보호 규칙이 활성화되지는 않는다.

## ship 하네스 (5단계)

[준비·사용법](../automation/README.md), [공통 절차](../automation/ship.md),
[Codex 스킬](../.agents/skills/ship/SKILL.md)을 따른다.
커밋 전에 민감 파일 경로를 검사하고, 완료된 변경을 검증한 뒤 요청 시 PR을 게시한다.
필수 CI가 모두 성공한 정확한 HEAD만 통과하며 자동 병합·배포는 하지 않는다.
하네스 자체 검사는 `python3 -m unittest discover -s automation/tests`로 실행한다.

이번 PR들은 #3 기능 → #4 CI → #5 하네스 순서로 쌓았다.
앞 두 PR(#3·#4)은 Create a merge commit으로 병합하면 누적 브랜치의 이력을 유지할 수 있다.
선행 PR 병합 후 후속 PR의 base를 main으로 변경한다(브랜치 삭제 시 GitHub가 자동 변경할 수도 있다).
중간에 squash를 선택하면 후속 브랜치를 새 main 위로 재정렬해야 할 수 있으므로 먼저 확인한다.
