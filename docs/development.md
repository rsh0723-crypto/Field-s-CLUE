# 개발 순서와 GitHub 설정

고정 합성 데모 생성·검사·삭제와 마이그레이션 0010은 [운영 안내](fixed-demo.md)를 따른다.

심사용 화면 동선과 세션 전환 회귀 검사는 [파일 없는 체험 안내](guided-demo.md)를 따른다.
프런트 검증에 `npm run test:unit --prefix frontend`를 포함한다(Node.js 24, 추가 패키지 없음).

공개 배포는 [제출용 데모 접근 제한](demo-access.md)의 관리자 비밀번호·체험 모드·0009 마이그레이션을 먼저 설정한다.
Render는 인증을 강제하며 비밀값 누락 시 자료 API를 차단한다. 기존 자료는 유지한다.

GitHub API가 차단된 클라우드에서도 브랜치 push 후 [GitHub Actions의 Draft PR 자동 생성](automatic-pr.md)을 사용할 수 있다.
저장소의 Actions PR 생성 허용 설정이 필요하며, 자동 병합은 하지 않는다.

주소 기반 위치 등록은 [주소 검색 설정과 API](farm-address.md)를 따른다. 서버 전용
`KAKAO_REST_API_KEY`를 설정하며, 기존 위치 테이블을 사용해 추가 마이그레이션은 없다.

원본 JSON이 없는 새 PC에서 초기 점검표를 만들려면 [서버 자료 복구 안내](checklist-recovery.md)를 따른다.
키는 서버 환경변수로만 읽고 Render Shell에서 실행한다. 기존 점검표와 응답은 덮어쓰지 않는다.

## 단계
1. 기본 토대(완료): 문서, 에이전트 지침, Git 제외·줄바꿈, 환경변수 예시.
2. 실행 뼈대(완료): backend/ FastAPI와 frontend/ Next.js, 버전·의존성 고정, 설치·실행 문서.
3. 첫 기능(완료): 합성 데이터 기반 밭·기록과 상태 저장, 의미 있는 테스트.
4. CI(완료): 로컬과 동일한 린트·타입 검사·테스트·빌드, 비밀값 검사.
5. ship: 공통 명세와 Codex 진입점, 민감 파일·PR 검사. 먼저 PR 생성과 CI 보고까지.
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
GitHub Actions의 `Project CI`는 PR과 main 푸시에서 실행된다. `backend`는 Python 3.12에서
Ruff와 pytest를 실행하고, `frontend`는 Node.js 24에서 `npm ci` 후 린트·타입 검사·빌드를 실행한다.
`secrets`는 Gitleaks로 Git 이력을 검사하고 탐지된 비밀값은 출력에서 가린다.
저장소 Secret 등록 없이 실행할 수 있다. 프런트엔드 작업은 Android용 정적 출력과 Capacitor 동기화도 검사한다. ship·푸시 알림은 후속 단계다.

## Android 로컬 개발

WP11의 Android 앱 ID는 `kr.fieldsclue.app`이다. 일반 웹은 기존 `npm run dev`,
`npm run build`, `npm start`를 사용한다. Android용 정적 출력은 `frontend/`에서 만든다.

```bash
npm ci
npm run build:android
npx --no-install cap sync android
npx --no-install cap open android
```

Android 빌드는 `out/`에 정적 파일을 만든다. 로컬 기본 API 주소는
`http://10.0.2.2:8000`이며 빌드 전에 `NEXT_PUBLIC_API_BASE_URL` 환경변수로 재정의할 수 있다.
Android Studio에서 에뮬레이터와 Debug 변형을 선택한다. Debug의 네트워크 설정은
에뮬레이터가 개발 PC에 접근하는 `10.0.2.2`에만 외부 HTTP를 허용한다.
[Capacitor Android 환경 설정](https://capacitorjs.com/docs/getting-started/environment-setup)을 따른다.

FastAPI는 개발 PC의 127.0.0.1:8000에서 실행한다. `CORS_ORIGINS`에 Android
WebView origin인 `http://localhost`를 포함한다. PowerShell에서는 저장소 루트에서 실행한다.

```powershell
$env:CORS_ORIGINS = '["http://localhost:3000","http://127.0.0.1:3000","http://localhost"]'
uv run --directory backend uvicorn app.main:app --host 127.0.0.1 --port 8000
```

에뮬레이터에서 앱을 연 뒤 ‘서비스 서버와 연결되었어요’ 표시를 확인한다.
Android의 카메라 미리보기는 촬영 결과를 최대 한 변 1600픽셀로 줄이고 EXIF를 복사하지 않는 JPEG로
다시 인코딩한다. 미리보기 아래에서 등록된 밭, 기존 사례, 부위와 사진 품질을 선택하고
‘사례에 사진 저장’을 누르면 재인코딩한 JPEG를 서버에 첨부한다.
Push와 운영 배포 설정도 이번 로컬 앱 범위에서 제외했다.

`Claude PR Review`는 같은 저장소의 검토 대상 경로를 변경한 준비 완료 PR에서
Claude GitHub App으로 1차 검토 댓글을 남긴다. 대상 경로는
[`claude-review.yml`](../.github/workflows/claude-review.yml)의 `paths`에 나열한다.
토큰은 GitHub Actions Secret `CLAUDE_CODE_OAUTH_TOKEN`으로 관리한다. 저장소 변수
`CLAUDE_REVIEW_MAX_TURNS`의 기본값은 20이며, 한 작업은 최대 12분 동안 실행된다.
같은 PR에서 검토 실행이 겹치면 이전 실행을 취소한다. 최종 확인은 사람이 병합 전에 수행한다.
검토 플러그인 실행과 PR 조회·diff·댓글 도구는 워크플로의 `--allowedTools`에 명시한다.
실제 댓글 검증은 변경된 워크플로가 기본 브랜치에 반영된 뒤 수행한다.

## 후보 규칙 도구 검증

```bash
uv run --project backend pytest backend/tests/test_candidate_rules.py
```

`app.rules.candidates`의 순수 함수 `rank_candidates`와 `next_question`은
호출자가 전달한 관측·검토된 관계를 처리한다. 후보 범위는 작물에 대한
검토된 `applies_to`로 정한다. 질문 선택은 검토된 `distinguished_by`로
남은 후보를 가장 균등하게 가르는 미사용 질문을 고르고, 동률이면 ID순으로 정한다.
보류 상태에서도 남은 후보를 유지하며 결과에 `RULE_VERSION`을 넣는다.

A6 임시 설정은 `app/rules/config.py`의 `GateSettings`에 있다.
기본 확보율은 1.0이며 상위 후보의 구분 단서를 대상으로 계산한다.
구분 단서가 없으면 상위 후보에 연결된 단서를 사용한다.
강한 근거 판정은 임시 순서값 1 이상이며, 강도가 비어 있으면 기본 가중치 1을 사용한다.
이 값은 합성 검증을 위한 관문 값이다. 기상 위험 임계값이나 발병 확률은 산출하지 않는다.
사진↔답변 비교에는 사람이 확인한 사진 소견을 별도 입력으로 사용한다.

## 사례 에이전트와 관측 확인

- `POST /farms/{farm_id}/cases/{case_id}/assistant/preview` 본문은 `observations` 목록이며,
  각 항목은 감별표에서 검토된 `clue_id`와 `support`, `counter`, `unknown`, `unreadable` 중 하나의 `state`를 받는다.
  기존 사례와 저장된 관측으로 후보·보류 결과를 계산하고 입력 목록에서 하나의 관측 초안을 제안할 수 있다.
- 응답의 `draft`가 있으면 내용을 확인한 뒤 `POST /farms/{farm_id}/cases/{case_id}/assistant/confirm`에
  `draft_token`과 `confirmed: true`를 보낸다. 토큰은 현재 서버 인스턴스의 서명으로 검증한다.
  재시작이나 여러 인스턴스 사이를 이동하면 같은 서버에서 초안을 다시 생성해야 한다.
  확인 후 `farmer` 관측 1건을 저장하며 같은 토큰으로 재시도해도 관측은 중복되지 않는다.
  이 응답의 `version`은 해당 사례의 저장 관측 건수다.
- 보호된 도구 계약은 `app.agent.schemas.TOOL_SCHEMAS`에 있다. 서버가 규칙과 근거를 조회하고,
  모델에는 고정 상태 값과 개수만 전달한다. 이름·좌표·사진·자유문·근거 원문은 전송하지 않는다.
  생육 단계와 시·군이 저장돼 있지 않으면 농장 문맥에서 미확인으로 반환한다.
- 모델은 설명 주제와 서버 목록의 번호만 반환할 수 있다. 목록 밖 번호, 추가 항목, 확정 문장이나 좌표 같은
  자유 출력은 검증에서 탈락하고, 같은 규칙 결과의 서버 템플릿으로 응답한다.
- OpenAI를 쓰려면 로컬 서버 설정에 `OPENAI_API_KEY`와 구조화 출력을 지원하는 `OPENAI_MODEL`을 설정한다.
  둘 중 하나라도 없으면 템플릿으로 응답한다. 어댑터는 [Responses API](https://developers.openai.com/api/reference/resources/responses/methods/create)의
  [구조화 출력](https://developers.openai.com/api/docs/guides/structured-outputs)과 `store: false`를 사용한다.

```bash
uv run --project backend pytest backend/tests/test_case_assistant.py
```

기본 검증은 `live`를 제외한다. 실제 요청 검증은 사용자가 로컬 키와 모델을 설정한 뒤
`uv run --project backend pytest -m live backend/tests/test_case_assistant.py`로 명시적으로 실행한다.

## 예보 보관과 알림함

개발 DB에 최신 마이그레이션을 적용하고, 밭 위치를 등록하거나 점검표에 예보 격자를 연결한 뒤
기존 서버 기상청 키로 명시적으로 실행한다.

```bash
uv run --directory backend python -m app.weather.collect --farm-id <밭 UUID>
```

- CLI는 기존 기상청 수집기를 사용한다. 같은 격자와 발표 시각이 보관돼 있으면 캐시를 재사용하며, 정규화된 시간별 강수형태와 원본 해시를 저장한다. 자동 스케줄과 Push는 후속 작업이다.
- ① 지역 요약은 알림 가능일 기준 한국 시각 하루 한 번 생성한다. 예보 범위와 비 예보 시각을 담는다. 여러 해 관측의 기후 추세 분석은 후속 작업이다.
- ② 사건 알림은 밭·사건당 한 건이다. 사건 시각이나 상태가 달라지면 같은 ID의 내용을 갱신하고 버전을 올린다. 사용자 응답은 유지된다.
- A4·A5 임시 설정은 `app/weather/alert_policy.py`에 있다. 21:00부터 06:00 전까지 새 알림을 보류한다. 이후 CLI를 실행할 때 유효한 알림이 알림함에 보인다. 비 예보 시각 사이가 6시간 이하이면 같은 사건으로 묶는다. 예보에 없는 시각은 미확인으로 취급한다.
- `GET /farms/{farm_id}/alerts`는 알림함 항목과 `official_prediction: false`(공식 예측 아님)를 반환한다. `PATCH /farms/{farm_id}/alerts/{alert_id}/response`에 `response` 값으로 `needed`, `not_needed` 또는 `null`을 보낸다.
- 웹과 Android의 일상 기록 화면에서 밭을 선택하면 해당 밭의 알림함을 볼 수 있다. 지역·시기 안내, 강우 사건 점검, 우리 밭 알림은 근거와 받은 시각(한국 시각)을 함께 표시한다. 알림마다 필요 여부를 저장하거나 미응답으로 되돌릴 수 있다.
- 예보 알림 로컬 검증은 `uv run --project backend pytest backend/tests/test_rain_alerts.py`로 가짜 기상청 응답을 사용한다.

## 사례 기반 알림과 다음 시즌 우선순위

A8·A8a 및 WP9 사용자 결정에 따라 ③ 우리 밭 알림은 같은 밭의 적격 사례당 한 건을 생성한다.
예보 격자나 API 키 없이 개발 DB에서 명시적으로 실행할 수 있다.

```bash
uv run --directory backend python -m app.weather.farm_alerts --farm-id <밭 UUID>
```

- 외부 확인 등급 `extension_center` 또는 `lab`이 있으면 `basis: confirmed_case`로 생성한다. 농가 확인만 있는 사례에는 `own_record_alerts`를 켰을 때 `basis: own_record`로 생성하고 “내 기록 기반”이라고 표시한다. 시스템 후보 기록은 알림 근거로 사용하지 않는다.
- 21:00부터 06:00 전까지 알림함 노출을 보류하며, 이후 명령 재실행 시 보류 알림을 노출한다. 외부 확인이 추가되면 미노출 알림의 근거를 갱신하고, 이미 노출된 알림은 그때의 근거를 보존한다. 농가 확인 알림을 끄면 새 알림 생성과 보류 알림 노출을 중지하며, 이미 노출된 이력은 유지한다.
- `GET /farms/{farm_id}/alerts/settings`의 기본값은 `own_record_alerts: false`와 `version: 0`이다. `PATCH`에 현재 버전과 새 설정을 보내며 버전이 다르면 409가 반환된다.
- `POST /farms/{farm_id}/alerts/next-season-priority`에 `previous_season`과 현재 순서의 `action_ids`를 보낸다. 같은 밭의 명시된 시즌에서 외부 확인된 사례에 직접 연결된 조치 ID를 앞으로 옮기고, 각 그룹 내부의 입력 순서를 유지한다. 시즌이나 조치 연결을 추정하지 않는다.
- 평가 집계는 노출된 `forecast`·`confirmed_case` 알림을 집계한다. `own_record`는 평가와 다음 시즌 우선순위에서 제외한다.

## 밭 위치와 기상청 격자

개발 DB에 `0007_farm_locations`까지 적용한다. 밭을 등록한 뒤 아래 위치 API를 이용할 수 있다.

- 일상 기록 화면에서 밭을 선택한 뒤 ‘밭 위치’에 WGS84 십진수 위경도를 입력하고 저장한다. 저장한 다음에는 격자와 버전을 표시하며, 위치 변경 시 위경도를 새로 입력한다. 버전이 충돌하면 최신 격자를 다시 불러온 뒤 입력한다.
- `PATCH /farms/{farm_id}/location` 본문은 `latitude`, `longitude`(WGS84 십진수), `version`이다. 최초 등록에는 버전 0을 보내며, 수정에는 최신 버전을 사용한다. 입력과 격자 범위를 확인한 뒤 최신 위치를 저장한다.
- `GET /farms/{farm_id}/location`과 위치 저장 결과는 `grid_nx`, `grid_ny`, `version`을 반환한다. 등록 전 조회 결과는 `null`이다. 입력 검증 실패와 버전 충돌 응답은 원래 위경도를 포함하지 않는다.
- 예보 보관 CLI는 등록 위치의 격자를 사용한다. 기존 밭은 점검표 격자를 계속 사용할 수 있다. 점검함의 기존 발표 기록과 수동 갱신은 해당 점검표에 확인된 격자를 기준으로 한다.
- 변환은 기상청의 Lambert 등각원추 5 km 격자에 대한 [기상청 연구보고서 부록 1](https://www.codil.or.kr/filebank/original/RK/OTKCRK181127/OTKCRK181127.pdf) 및 [좌표 변환식 §II](https://journal.kaopg.or.kr/articles/xml/k9OX/)를 따른다. 이 격자는 [단기예보 조회 서비스](https://www.data.go.kr/data/15084084/openapi.do)의 입력이다. 밭 실측이나 행정구역 결과를 의미하지 않는다.
- 정확한 위치는 서버 DB에만 저장한다. 변환에 외부 주소 검색이나 LLM을 사용하지 않으며, 검증은 공개 투영 기준점과 합성 좌표로 수행한다.

## 사례 사진 접수와 수동 삭제

사진과 증상 응답에는 개발 DB의 사례 및 지식베이스의 부위·단서 ID를 사용한다.
Android 사진 미리보기에서 밭을 선택한 뒤 ‘새 사례 등록’을 누르면 작기 이름을 입력할 수 있다.
등록한 사례가 자동으로 선택되면 부위와 품질을 선택해 같은 사진을 첨부할 수 있다.

- `POST /farms/{farm_id}/cases`는 `registration_id`(요청 UUID)와 작업자가 지정한 `season`(앞뒤 공백을 제외한 1~32자)을 받는다. 새 사례의 상태는 `open`이고 등록 결과는 사례 ID와 UTC 개설 시각이다. 같은 밭·작기와 함께 같은 요청 UUID를 다시 보내면 기존 결과를 반환하며, 밭이나 작기가 다르면 409로 응답한다.
- `GET /farms/{farm_id}/cases/photo-options`는 해당 밭의 사례 ID와 개설 시각, 등록된 부위 ID와 라벨을 조회한다. `case_offset`과 `part_offset`으로 각각 50개씩 더 볼 수 있다.

- `POST /farms/{farm_id}/cases/{case_id}/photos?part_entity_id=…&quality=…`의 본문에 이미지 바이트를 보낸다. `Content-Type`은 `image/jpeg` 또는 `image/png`다. 품질은 사용자가 `ok`, `retake`, `unreadable` 중에서 고른다. 앱이 같은 `upload_id`를 다시 보내면 동일 사례·부위·품질·사진 내용일 때 기존 결과를 반환한다. 조건이 달라지면 409로 응답한다.
- 사진 한 장의 입력 및 저장 한도는 8 MiB다. 한 변 8192픽셀, 총 2000만 픽셀을 넘는 이미지와 애니메이션은 거부한다. JPEG로 재인코딩할 때 촬영 방향을 보정하고 EXIF·GPS 등 원본 메타데이터를 제거한다. 서버는 `uploads/case-photos/`에 저장본만 쓰고 저장본의 SHA-256을 기록한다.
- `POST /farms/{farm_id}/cases/{case_id}/observations` 본문은 `clue_id`, `state`, 선택적인 `photo_id`다. 상태는 `support`, `counter`, `unknown`, `unreadable`이다. 출처는 사람이 입력한 `farmer`로 저장된다.
- `DELETE /farms/{farm_id}/cases/{case_id}/photos/{photo_id}`는 저장본과 사진 레코드를 지운다. 연결했던 증상 응답은 사진 참조를 해제한 상태로 보존한다. A7이 확정되기 전에는 수동으로 삭제하며 자동 삭제 일정은 없다.
- 합성 검증은 `uv run --project backend pytest backend/tests/test_photo_intake.py`로 실행한다.

## 사례 저장 검증

사례 저장 테이블은 감별 지식베이스 리비전 `0004_kb` 다음인 `0005_cases`에서 추가한다. 로컬 시험은 개발 DB 또는
pytest가 만드는 임시 SQLite에서 수행한다. Android 사진 첨부 화면은 사례 등록과 사진 업로드 API를 함께 사용한다.

- 시스템 후보 기록과 명시적 확인 기록은 별개의 쓰기 경로다. 확인 등급은 A3의 `farmer`, `extension_center`, `lab`이다.
- 지식 엔터티 ID는 서비스 경계에서 확인할 안정적인 참조값이다.
- 조치의 초기 상태부터 이력을 남긴다. 같은 상태를 현재 버전으로 다시 저장하면 이력을 추가하지 않고, 오래된 버전은 충돌로 처리한다.

```bash
uv run --project backend pytest backend/tests/test_case_storage.py
```

## 공식 원문 문단 적재

원문 JSON 형식, 점검표 NCPMS 본문 추출, 재적재·충돌 규칙, Render 명령은 [official-passages.md](official-passages.md)를 따른다.

```powershell
py -3 -m uv run --project backend pytest backend/tests/test_official_passages.py
```

## 감별표 CSV 가져오기

전용 개발 DB에 `0004_kb`까지 마이그레이션을 적용한 뒤 저장소 루트에서 실행한다.

```bash
uv run --directory backend python -m app.knowledge.import_csv ../data/local/differential.csv
```

UTF-8 CSV(선택 BOM)의 헤더는 아래 열을 각각 한 번 포함한다. 열 순서는 자유이며 한 행은 관계 하나다.

```text
relation_id,candidate_id,candidate_label,relation,object_id,object_kind,object_label,crop_id,crop_label,polarity,strength,source_id,source_title,source_url,publisher,license,passage_id,ordinal,passage_text,locator
```

- 조건 목적어는 `clue`이며 `risk_condition`에는 `source_id`부터 `locator`까지 모두 필요하다. 다른 관계의 출처는 아홉 열을 모두 채우거나 모두 비운다.
- `has_clue`에는 `support`, `counter`, `exclude` 중 하나가 필요하다. `strength`는 선택적인 양의 정수 순서값이다.
- 같은 CSV 안에서 공유하는 ID의 정의는 일치해야 한다. 엔터티 종류는 같은 ID에 고정되며 출처나 문단 내용을 바꾸려면 새 ID를 사용한다.
- 재가져오면 같은 엔터티와 관계의 버전이 증가하고, 해당 관계는 다시 `draft`가 된다. 한 행이라도 잘못되면 전체를 취소한다.
- URL은 출처 식별용으로 저장한다. CLI는 네트워크를 사용하지 않는다. 시험 후보 ID는 `CAND_SYN_1`처럼 합성 값으로 만든다.

## 밭·기록·상태 저장

화면에서 밭 이름·정식일·연작 여부를 입력한 뒤 밭을 선택한다.
날짜·물주기/비료/방제/증상 관찰/기타·내용·상태를 저장하고,
각 기록 아래 했어요/나중에/모르겠어요로 상태를 변경한다.
입력은 구조화된 직접 기록이며 AI 추출이나 위험 판단을 수행하지 않는다.
새로고침·서버 재시작 후에도 DB에 유지된다. 상태 변경은 버전 검증으로 덮어쓰기를 방지하고 이력을 남긴다.
증상 관찰은 확정 진단을 뜻하지 않는다. 지도·정확한 좌표·사진은 이번 범위에 없다.

## 사이버식물병원 CSV 코드 집계

사용자가 확보한 진단증상이미지 CSV를 `data/local/` 아래에 두고, 저장소 루트에서
해당 폴더 기준의 상대 경로로 실행한다.

```bash
uv run --directory backend python -m app.knowledge.plant119_csv plant119.csv
```

CP949 CSV에는 `이미지번호`, `작목번호`, `증상분류번호`가 각각 한 열씩 필요하다.
번호는 앞자리 0을 보존한 문자열로 처리한다. 빈 번호·잘못된 행·중복 이미지번호가
있으면 집계를 중단한다. 출력 JSON에는 전체 건수, 작목별·증상분류별 건수와 두 코드를
조합한 건수가 포함된다. 코드의 의미와 `kb_code_mappings` 연결은 B7 코드표가 확보된 뒤 다룬다.
CSV는 로컬에 보관하며 이미지를 수집하거나 DB에 적재하지 않는다.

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
- 로컬의 로그인 없는 개발은 127.0.0.1에서만 사용한다. 공개 제출 데모는 관리자·읽기 전용 역할과 API 한도를 적용한다.
  공용 합성 자료만 사용하며 개인 회원별 농장 분리와 실농가 개인정보 운영은 후속이다.
- 초기화 실패 후에는 연결 설정을 확인한다. DATABASE_URL이나 키 값을 로그·이슈에 붙이지 않는다.

## 프로토타입 점검함 이전 (4단계 기능)

`prototypes/local-checklist`는 원본 참고용으로 보존한다. 새 점검함은
FastAPI + Next.js + 기존 DB를 사용하며 PowerShell·별도 app.py 서버 없이 작동한다.
외부 API 자동 호출과 토양 XML 화면은 이번 이전 범위에 포함하지 않았다.

1. 기존 DB를 보존하고 아래 명령으로 새 테이블만 추가한다.

   ```powershell
   uv sync --project backend --frozen
   uv run --directory backend alembic upgrade head
   ```

2. 위의 설치·실행 절차대로 백엔드 8000, 프런트 3000을 실행한다.
3. 화면에서 시험용 밭을 등록하거나 선택한다.
4. ‘저장한 자료로 점검표 만들기’를 열고 로컬 파일을 선택한다.
   - 필수: `ncpms-pepper-anthracnose-detail.json` (SVC05 상세 응답)
   - 필수: `forecast-날짜-시각.json` (기상청 getVilageFcst 원본 응답)
   - 선택: `checklist-responses.json` (기존 응답)
   - `hourly.csv`, `daily.csv`, `checklist-live-*.json`, `.env`는 입력 대상이 아니다.
5. 해당 자료가 선택한 밭의 자료임을 확인하고 가져온다.
   현재 farms에는 위치·격자 연결이 없어 사용자 확인을 요구한다. 격자 자동 매핑은 후속 단계다.
6. 응답 버튼, 근거 펼치기, 응답 이력, 새로고침을 확인한다.

파일을 이동할 필요 없이 기존 로컬 `data` 폴더에서 선택할 수 있다.
파일은 수정하지 않는다. DB에는 선택된 근거 문단과 예보 요약·비 예보 시각만 저장한다.
임의 JSON 필드, 이미지 목록, API 키를 저장하는 원본 보관 기능은 제공하지 않는다.
BOM이 있는 Windows JSON도 지원한다. 각 파일 최대 2MB, 전송 합계 최대 3MB다.

### 상태 이전과 재생성

- 점검 전용 상태: `pending`(미확인), `done`(했어요), `later`(나중에), `unsure`(모르겠어요).
  일상 기록의 `unknown`과는 별도 계약이다.
- 기본 점검의 응답은 같은 밭에서 재생성해도 유지된다. 매일 자동 초기화하지 않는다.
- 비 관련 점검은 예보 발표 시각을 범위 키로 사용한다. 새 발표는 새로운 점검이며
  동일 강우 사건의 중복 제거는 후속 단계다.
- 이전 JSON 응답은 처음 생성하는 항목에만 초기값으로 적용한다. 이미 존재하는 DB 응답은
  덮어쓰지 않는다. 최초 가져오기에 응답 파일을 빠뜨렸다면 자동 재적용하지 않는다.
- 기존 응답 파일은 안동 테스트 범위 `4717031022:91:107`만 지원한다. 다른 밭 키는 거부한다.
  기존 파일에서 다른 농장으로 자동 추정하거나 일상 기록으로 변환하지 않는다.
- 동일 자료의 중복 생성은 제한하고, 과거 발표를 가져와도 최신 발표가 기본 표시된다.
- JSON 응답 기록과 DB는 양방향 동기화하지 않는다. 이전 이후에는 새 화면을 사용한다.
- 응답 저장에는 version을 보내며 오래된 버전은 409로 거부한다. 변경 시 UTC 이력을 남긴다.

### 예보 해석

기온·습도·강수확률·강수형태·강수량을 예보 시각별로 묶고 누락·중복·알 수 없는 코드를 거부한다.
현재 이후 제공 시각에 PTY 1/2/4(비·비/눈·소나기)가 있을 때만 비 점검을 추가한다.
빈 시각을 보간하거나 PCP 문자열을 합산하지 않는다. 과거 자료에서는 기본 점검만 생성한다.
생성 당시 검사한 시각 수를 표시하며 저장 후 시간이 흘러도 실시간 재계산한 수처럼 표시하지 않는다.
전체 예보 기간 경과와 발표 후 4시간 경과를 화면에 안내한다. 4시간 경과는
공식 만료 시각이나 새 발표 수신 여부를 뜻하지 않는다.
이 기능은 자체 점검이며 공식 예측·발병 확률·위험 등급을 산출하지 않는다.

### API

- `POST /farms/{farm_id}/checklists/import`: `{ncpms, forecast, legacy_responses?, confirmed_mapping:true}`.
  `ncpms`, `forecast`는 위 원본 JSON 객체다. 오류·부분 페이지·혼합 발표/격자는 거부한다.
- `GET /farms/{farm_id}/checklists/latest`: 최신 발표 점검표, 없으면 null.
- `PATCH /farms/{farm_id}/checklists/tasks/{task_id}/status`: `{status, version}`.
- `GET /farms/{farm_id}/checklists/tasks/{task_id}/history`: 초기값과 응답 변경 이력.

### 검증 범위

기존 검증 명령을 그대로 사용한다. 테스트는 합성 데이터로 수행하며 실제 공공 API를 호출하지 않는다.
SQLite에서 새 마이그레이션 반복 실행, 밭 분리, 재시작 후 유지, 기존 응답 이전,
발표별 비 점검, 입력 오류와 응답 충돌을 검증한다.
PostgreSQL에서의 실제 실행·외부 API 자동 수집·인증·배포는 별도 검증 대상이다.

## 최신 예보로 갱신

저장 자료로 만든 점검함에서 ‘최신 예보로 갱신’을 누르면 서버가 기상청
`getVilageFcst`를 HTTPS로 호출하고 같은 밭의 점검표를 다시 생성한다.
보류한 농식품 기상관측현황 API는 호출하지 않는다. NCPMS도 다시 호출하지 않고
처음 가져온 배치의 증상·발생생태 근거를 재사용한다.

### Windows 설정

1. **저장소 루트** `Field-s-CLUE/.env`에 기존 키를 설정한다.
   `prototypes/local-checklist/.env`나 `frontend/.env.local`에만 있으면 서버에서 읽지 못한다.
   `.env.example`에는 실제 값을 넣지 않는다. 기존 DATABASE_URL 등의 설정은 보존한다.

   ```dotenv
   ShortTerm_Forecast_OPENAPI_KEY=발급받은키
   ```

2. 백엔드 터미널에서 Ctrl+C로 종료하고 다시 실행한다.

   ```powershell
   py -3 -m uv run --directory backend uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
   ```

3. 프런트도 새 코드를 받은 후 재시작한다. OneDrive에서 Turbopack 파일 변경 대기가
   반복되면 다음 명령으로 Webpack을 사용한다.

   ```powershell
   npm.cmd run dev --prefix frontend -- --webpack
   ```

4. 밭 선택 → 저장 자료 가져오기(처음 한 번) → 최신 예보로 갱신.
   이미 가져온 밭은 파일을 다시 선택하지 않아도 된다.

기존 마이그레이션 0002가 적용된 환경에서는 이번 갱신 기능에 추가 DB 변경이 없다.

### 계약과 실패 처리

- `POST /farms/{farm_id}/checklists/refresh`, 본문 `{batch_id: 현재 점검표 UUID}`.
- 처음 가져온 자료에 연결된 격자만 갱신한다. 밭 이름으로 위치를 추측하지 않는다.
- 한국 시각의 발표 시각 02/05/08/11/14/17/20/23시 중 **1시간이 지난 가장 최근 발표**를 선택한다.
  실제로 방금 발표한 자료보다 보수적인 선택이며 최신 발표의 즉시 제공을 보장하지 않는다.
- 같은 발표 또는 더 새로운 발표가 이미 저장돼 있으면 외부 호출 없이 기존 점검표를 반환한다.
- 한 프로세스에서 갱신 하나만 수행하고 같은 격자·발표의 반복 시도는 30초 제한한다.
  다중 워커·서버에 걸친 전역 제한은 아직 지원하지 않는다.
- 요청별 연결 대기 최대 8초, 페이지 사이 전체 경과 30초 제한, 최대 10페이지다.
  클라이언트는 갱신 요청에 45초를 기다린다. 시간 초과 후에는 점검표 새로고침으로
  서버의 최종 저장 여부를 먼저 확인한다.
- JSON뿐 아니라 XML 인증 오류·부분 페이지·혼합 발표/격자·오류 코드를 검증한다.
  HTTPS 인증서 검증을 유지하고 리디렉션은 따르지 않는다. 키·원본 오류·요청 URL을
  API 오류나 앱 로그로 출력하지 않는다. 인코딩/디코딩 키를 모두 지원한다.
- 실패하면 기존 배치·응답을 유지한다. API 실패를 ‘비 없음’으로 바꾸지 않는다.
- 기본 완료·보류 상태는 유지하고, 비 점검은 새 발표 시 새 항목으로 생성한다.
- 서버가 수집한 배치에는 API 수집 시각을 저장하고 화면에 한국 시각으로 표시한다.
  기존 근거의 원문 내용·시간을 새로 수집한 NCPMS 자료로 표현하지 않는다.

자동 수집 테스트는 가짜 응답으로 실행한다. 실제 키로 공공 API를 호출하는 검증과는 구분한다.

## 검토된 조치 표시

조치 버전의 일반·약제 분류, 조회 계약과 시험 명령은 [검토된 조치 표시](reviewed-actions.md)를 따른다.

## 지역 토양 참고 정보

선택한 밭의 비료 카드 안 ‘우리 지역 흙 통계 · 내 밭 아님’ 접기에 지역 토양 자료를 표시한다(자료가 없으면 숨김).
키 없이 기존 배수등급·고추 토양적성 XML을 가져오는 기능이다. 외부 API는 호출하지 않는다.

새 코드를 받은 뒤 백엔드를 종료하고 새 테이블을 적용한다.

```powershell
py -3 -m uv run --directory backend alembic upgrade head
```

기존 0001·0002 테이블을 삭제하지 않고 0003의 `farm_soils`만 추가한다.
기존 기록·점검표·응답은 유지한다. 서버 두 개를 재시작한 뒤:

1. 관리자로 들어가 밭 선택 → 비료 카드 → ‘우리 지역 흙 통계’ → ‘관리자 · 지역 흙 통계 XML 가져오기’.
2. 로컬의 `soil-drainage-4717031022.xml`과
   `soil-pepper-suitability-4717031022.xml`을 선택한다.
   파일은 보통 `prototypes/local-checklist/data/` 또는 기존 실험 폴더의 data에 있다.
3. 두 파일이 선택한 밭의 지역 자료임을 확인하고 저장한다.
4. 지역명·법정동코드·면적표·자료 내 합계·가져온 시각을 확인한다.

파일이 없으면 기존 `test-soil-properties.ps1`, `test-soil-suitability.ps1`을
기존 로컬 키가 있는 프로토타입 폴더에서 실행해 다시 생성할 수 있다.
이 기능은 토양 API 키를 추가 설정할 필요가 없으며 XML 원본을 수정하지 않는다.
파일은 각 100KB, 전송 합계 250KB까지 지원한다. UTF-8(BOM 포함)·UTF-16 파일을 읽는다.

### 지역 자료 해석

- 배수등급·토양적성별 면적 단위는 ha다. 분류명은 제공 명세서에 따른다.
- 비율은 **각 자료에 실린 면적 합계(기타 포함)**를 분모로 계산한다.
  행정구역 전체 면적 또는 밭 면적과 동일하다고 가정하지 않는다.
- 합계가 0이면 비율은 ‘계산 불가’다. 결측·음수·NaN·무한대는 0으로 바꾸지 않고 거부한다.
- XML에는 원자료 기준일이 없어 ‘제공되지 않음’으로 표시한다. 가져온 시각을 기준일로 쓰지 않는다.
- 이 통계로 밭의 배수등급·작물 적합성·병 발생 원인을 확정하거나 위험 점수를 계산하지 않는다.
- 토양 자료가 없어도 기상 점검과 일상 기록은 사용할 수 있다.
- 두 파일의 법정동코드·지역명이 같아야 하며 적성 자료는 고추(CR022)만 지원한다.
  현재 밭 위치 자동 매핑이 없어 사용자의 지역 확인을 받는다.

### API와 저장

- `GET /farms/{farm_id}/soil`: 연결 자료 또는 null.
- `POST /farms/{farm_id}/soil/import`:
  `{drainage_xml, suitability_xml, confirmed_mapping:true, version}`.
  최초 version=0, 갱신은 GET의 현재 version을 사용한다.
- 밭별로 정규화한 최신 자료 하나를 저장한다. 같은 자료 재입력은 version·시각을 바꾸지 않는다.
  다른 자료로 교체하면 version이 증가한다. 원본 스냅샷 이력은 아직 별도 보관하지 않는다.
- 원본 전체 대신 필요한 코드·지역명·분류별 면적·고정된 공식 출처만 저장한다.
- 손상 XML·오류 응답·자료 불일치·버전 충돌은 저장 전 거부하며 기존 자료를 보존한다.
- XML DTD·엔티티 선언을 거부하고 외부 참조를 읽지 않는다.

검증은 합성 XML로 수행한다. 이전 마이그레이션의 기록 보존, 재시작 유지,
밭별 분리, 손상 파일, 크기 제한, 충돌과 0 면적을 확인한다.
확보 데이터 전체 현황은 [데이터 목록](data-inventory.md)을 참고한다.


## WP13 상대 날짜 해석

`app.record_dates.interpret_record_date(text, reference)`는 일상 기록 초안용 순수 함수다.
LLM·외부 API·DB·시스템 현재 시각을 사용하지 않는다. 화면/API 연결과 사용자 확인 후 저장은 WP14 범위다.

```python
from datetime import date
from app.record_dates import interpret_record_date

result = interpret_record_date("어제부터 오늘까지 관찰", date(2026, 11, 20))
assert result.start == date(2026, 11, 19)
assert result.end == date(2026, 11, 20)
```

- `reference`가 `date`이면 호출자가 정한 한국 달력 기준일로 사용한다. 시간대가 있는 `datetime`이면
  기존 기상 계약과 같은 KST(UTC+09:00)로 변환한다. 시간대 없는 `datetime`과 잘못된 입력 타입은 예외로 거부한다.
  과거 한국 표준시 변경 이력까지 재현하는 시간대 변환 기능은 아니다.
- 지원: 오늘·어제·그제·내일, 숫자 N일 전, 지난주/이번 주 요일, 지난달 N일,
  M/D·M월 D일, YYYY-MM-DD·YYYY/M/D·YYYY년 M월 D일. 조사와 공백을 포함한 문장 안에서 찾는다.
- 주는 월요일~일요일이다. 요일이 없는 '이번 주'와 '지난주'는 그 주의 양 끝 날짜를 반환한다.
- 기간은 `A부터 B까지`만 지원하며 양 끝 날짜를 포함한다. A와 B는 각각 단일 날짜여야 한다.
  역순 기간·끝점 누락·날짜 나열은 추측하거나 자동 정렬하지 않는다.
- 연도가 없는 월/일은 기준일의 연도로 해석하고 `assumed_year=True`를 반환한다.
  가까운 과거 연도로 바꾸거나 `12/31부터 1/2까지`를 자동으로 다음 해까지 늘리지 않는다.
- 성공: `status="resolved"`, `start`, `end`(단일 날짜면 같음), `assumed_year`, `rule_version="record-dates-1"`.
- 해석 불가: `status="unresolved"`, 날짜는 모두 `None`, `reason`과 고정 확인 질문을 반환한다.
  원문·이름 등 입력 내용은 결과나 로그에 복사하지 않는다.
- 윤년·월말·연말·유효하지 않은 날짜·계산 범위 초과를 검사한다. 2,000자를 넘는 입력은 해석하지 않는다.
- '지난 장마 때', '작년 이맘때', 대략적인 날짜, 지원하지 않는 날짜 수식이나 여러 날짜가 남으면 보류한다.
  지원 문법만 다루는 파서이며 임의의 한국어 문장 의미·부정·정정 관계를 완전히 이해하는 기능은 아니다.
  결과는 저장된 사실이 아닌 초안용 값이다. 후속 저장 흐름은 사용자 확인을 거쳐야 한다.
- 출처/범위: `codex-handoff.md` WP13. 주 시작일·연도 생략·기간 처리는 위에 명시한 제품 계약이며 병해 위험 판단과 무관하다.

```powershell
py -3 -m uv run --project backend pytest backend/tests/test_record_dates.py
```

고정 기준일 표 시험, 한국 자정 전후 UTC 시각, 월·연 경계, 윤년 366일에 대한 N일 전 계산,
모호·잘못된 입력의 날짜 미생성을 검사한다. 추가 의존성과 마이그레이션은 없다.

## WP14 자유 기록 초안

일상 기록 한 문장(말로 적기·직접 입력)을 작업 종류·날짜 **초안**으로 나누고, 사용자가 확인해야 `records`에 저장한다.
규칙만 사용하며 LLM을 호출하지 않는다(`mode: "rules"`). LLM 구조화는 B2 기준으로 후속 검토한다.

- `POST /farms/{farm_id}/record-drafts` `{text, kind?, recorded_on?}` → 초안. **저장하지 않는다.**
  - 날짜: WP13 `interpret_record_date`, 기준일은 서버의 한국 날짜. 기간·해석 불가면 `question_kind: "date"`.
  - 작업 종류: 키워드 규칙(물주기·비료·방제·증상 관찰). 해당 없음이나 둘 이상이면 추측하지 않고 `question_kind: "kind"`.
  - 질문은 한 번에 하나다. 화면은 사용자가 고른 `kind`·`recorded_on`을 같은 문장과 다시 보낸다.
  - 원문은 기록 메모에 그대로 둔다. 약제명을 추출·추천·보정하거나 희석배수를 만들지 않는다.
- `POST /farms/{farm_id}/record-drafts/confirm` `{draft_token, confirmed: true}` → 기록 생성(201). 서명된 초안만 받고,
  다른 밭 토큰은 404, 위조·만료된 서버 키는 422다. 같은 초안을 다시 보내면 같은 기록을 돌려준다.
- 입력 오류 응답에는 원문을 되돌려 주지 않는다. 서버 재시작 시 서명 키가 바뀌어 기존 초안은 다시 만들어야 한다.
- 공용 데모에서는 관리자만 호출할 수 있다(POST).

```powershell
py -3 -m uv run --project backend pytest backend/tests/test_record_drafts.py
```

## 밭 구역 배치 (My Farm 꾸미기)

My Farm의 '밭 꾸미기'에서 사용자가 그린 **사각형 구역 배치**를 버전으로 저장한다.
사용자의 꾸미기 그림이며 실제 필지·면적·정식 기록이 아니고, 위험 규칙에 쓰지 않는다. 캐릭터 꾸미기는 기기에만 저장한다.

- `GET /farms/{farm_id}/layout` → 최신 배치 또는 `null`.
- `POST /farms/{farm_id}/layout` `{base_version, columns, rows, zones: [{crop, x, y, w, h}]}` → 새 버전(201).
  - 저장할 때마다 새 버전을 **추가**하고 이전 버전은 고치지 않는다(구조 변경 이력).
  - `base_version`이 최신 버전과 다르면 409. 처음 저장은 `base_version: 0`.
  - 밭은 최대 64×64 칸, 구역은 최대 40개이며 밭 밖으로 나갈 수 없다.
  - `crop`은 화면의 작물 목록 코드(`pepper`, `eggplant`, `napa` 등)다. 새 꾸미기 작물은 백엔드 변경 없이 추가한다. MVP 분석은 고추만 한다.
- 마이그레이션 `0012_farm_layouts`(테이블 1개 추가). 운영 DB 적용은 사람이 한다.

```powershell
py -3 -m uv run --project backend pytest backend/tests/test_farm_layout.py
```

## Clue 대화와 말로 적기 (화면)

- `/clue` 대화는 [WP14 기록 초안](#wp14-자유-기록-초안) API만 사용한다. 질문 1개씩(작업 종류 버튼·날짜 선택)을 거쳐 `기록에 저장`을 눌러야 저장한다.
  증상 문장은 '단서 노트'로 보이며 관측한 사실(원문) / 겹친 조건(점검함 링크, 공식 예측 아님) / 아직 모르는 것을 나눈다. 병명·약제를 만들지 않는다.
- Today 입력과 빠른 질문은 `/clue?q=`로 넘어간다(문장은 저장소·로그에 남기지 않는다).
- 말로 적기: Android 앱은 `@capacitor-community/speech-recognition`(기기 음성 인식, `RECORD_AUDIO` 권한), 웹은 브라우저 음성 인식.
  처음 사용할 때 "음성이 구글 서버에서 처리될 수 있어요 · 앱은 음성 원본을 저장하지 않아요" 안내를 보여 준다. 지원하지 않는 환경에서는 마이크 버튼을 숨긴다.
- 체험(읽기 전용) 계정은 초안을 만들지 않고 안내만 보여 준다.
- 사진 첨부는 기본으로 켜져 있고 `NEXT_PUBLIC_PHOTO_UPLOAD=off`로 끈다. 백엔드는 `PHOTO_UPLOAD_DIR`(운영 `/var/data`) 아래 `case-photos/`에 저장한다([재개 결정](fixed-demo.md#사진-저장-재개-2026-11-22-사용자-결정)).
- Android 에뮬레이터·실기기에서 한국어 인식과 권한 요청은 사람이 확인한다(자동 검사 범위 밖).
