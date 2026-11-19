# Codex 인수인계와 자동화 작업 목록

자동화 에이전트(Codex 등)는 이 문서와 [AGENTS.md](../AGENTS.md), [target-architecture.md](target-architecture.md)를 먼저 읽는다.
작업 패키지는 위에서부터 순서대로 진행한다. 각 패키지는 별도 브랜치와 PR 하나로 끝낸다.

## 1. 현재 상태 (2026-11-19, main `c66ee50`)
- 구현됨: 밭·기록·상태 이력, 점검함(NCPMS 상세 + 기상청 예보 JSON), 서버의 '최신 예보로 갱신',
  지역 토양 참고 표, 안동 ASOS 과거 기상 수집 스크립트(prototypes/).
- 없음: CI, 알림, 감별 지식베이스, 사례 테이블, 사진 접수, LLM, 인증, 배포, Capacitor 앱.
- 사이버식물병원 진단증상이미지 CSV(15151054): `이미지번호, 작목번호, 증상분류번호`, 1,740행, CP949.
  작목 400·541·146 세 개. 사진·URL·코드표는 포함되지 않는다. 코드표와 D6 API 계약은 미확인.

## 2. 사용자 결정 항목

자동화 전에 **사람이 정할 것**이다. '기본안'은 결정 전까지 자동화가 임시로 따르는 값이며 확정이 아니다.
결정하면 이 표의 상태를 '확정'으로 바꾸고 값을 적는다.

### A. 도메인 (자동화가 대신 정하지 않는다)
| # | 항목 | 기본안 (임시) | 상태 |
|---|---|---|---|
| A1 | 혼동 후보 2~3종과 비병해 후보 | 합성 후보 `CAND_SYN_*`로만 구현, 실제 병명 시드 금지 | 미정 |
| A2 | 감별표 검토자와 검토 절차 | 검토자 없으면 모든 관계 `draft` | 미정 |
| A3 | 진단 확인 등급 (누가 원인을 확인했는지와 그 근거의 강도) | farmer(농가 판단) · extension_center(농업기술센터 등 전문가 육안·상담) · lab(검사기관 분석). 시스템 후보는 등급이 아니라 별도 테이블 | **확정** |
| A4 | 알림 빈도 상한·조용한 시간 | ② 사건당 1회, ① 하루 1회 요약, 21~06시 보내지 않음 | 제안 |
| A5 | 강우 사건 묶기 간격 | 설정값 6시간, 위험 판단에 사용 금지 | 제안 |
| A6 | 판단 보류 관문 수치 | 보수적(보류 쪽) 설정값, 검증 전 임시 | 미정 |
| A7 | 사진 보관 기간·동의·삭제 | 로컬 `uploads/`만, 기간 미정이면 수동 삭제 API 제공 | 미정 |
| A8 | 다음 시즌 가중에 쓸 확인 등급 | extension_center · lab만. 평가·지식·학습에도 이 두 등급만 사용 | **확정** |
| A8a | 내 기록 기반 알림 | 밭별 설정 `own_record_alerts`(기본 꺼짐). 켜면 farmer 등급 기록으로 ③ 알림을 "내 기록 기반"으로 표시해 보냄. 점검 순서 가중·평가·지식·학습에는 쓰지 않음 | **확정** |

### B. 제품·기술
| # | 항목 | 기본안 (임시) | 상태 |
|---|---|---|---|
| B1 | 모바일 방식 | **Capacitor** + Next.js 정적 출력 | **확정** |
| B1a | 앱 ID·우선 플랫폼 | Android 먼저, `kr.fieldsclue.app` | **확정** |
| B1b | Push 계정 | WP11에서는 Push를 보류한다. FCM·APNs 계정은 후속 연결 시 결정 | WP11 범위 확정 |
| B2 | LLM 공급자·모델 | 실제 키 사용 가능. 키는 사용자 서버 `.env`에만 두고 자동화 환경·CI에는 주지 않음(C3). 기본 테스트는 가짜 구현, 실제 호출은 `live` 표시 시험을 사용자가 직접 실행. 공급자는 OpenAI(`OPENAI_API_KEY`). 모델 이름은 설정값 | **확정** |
| B3 | 운영 DB | 로컬 SQLite, PostgreSQL 호환 유지 | 미정 |
| B4 | 인증 | 단일 사용자 로컬 데모 유지 | 미정 |
| B5 | 배포 환경 | WP11은 로컬 Android 에뮬레이터와 개발 PC의 FastAPI로 검증한다. 운영 배포는 미정 | WP11 범위 확정 |
| B6 | 예보 자동 수집 실행 위치 | CLI 명령만 제공, 상시 스케줄러는 B5 이후 | 제안 |
| B7 | D6 API와 코드표 제공 | 받기 전에는 CSV 가져오기만, 코드 해석 없음 | 대기 |

### C. 자동화 운영
| # | 항목 | 기본안 | 상태 |
|---|---|---|---|
| C1 | 권한 | 브랜치·PR까지. main 병합·배포·운영 DB 마이그레이션은 사람 | **확정** |
| C2 | 완료 조건 | 각 패키지의 '완료 조건' + development.md 검사 명령 통과 | 제안 |
| C3 | 비밀값 | 자동화 환경에 실제 키를 주지 않는다. 테스트는 가짜 응답 | **확정** |
| C4 | 검토 필수 경로 | `app/rules/`, `app/knowledge/`, `backend/migrations/`, 조치·알림 문구, 개인정보 처리. Claude가 PR에서 1차 검토(WP0b), 사람이 병합 전 최종 확인. Claude GitHub App으로 연결(WP0b). 연결 전까지는 사람이 직접 검토 | **확정** |
| C5 | 중단 조건 | 같은 검사 3회 실패, 범위 밖 변경 필요, 도메인 결정 필요 → 멈추고 PR에 질문 기록 | 제안 |
| C6 | PR 크기 | 패키지 1개 = PR 1개, 무관한 리팩터링 금지 | 제안 |

## 3. 작업 패키지

표기: 🔓 결정 없이 진행 가능 / 🔒 표의 결정이 필요(그 전엔 합성·설정값으로만).

선행 관계: WP0 → (WP0b, WP1, WP2, WP4, WP5 병렬 가능) → WP3(WP1·WP2 필요), WP6(WP2), WP7(WP1), WP10(WP1)
→ WP8(WP3·WP7) → WP9(WP2·WP4) → WP11(B1a·B1b·B5 결정 후).
시작 프롬프트는 [codex-kickoff-prompt.md](codex-kickoff-prompt.md)에 있다.

### WP0 CI 🔓
- GitHub Actions: `uv run --project backend ruff check backend`, `uv run --project backend pytest backend/tests`,
  frontend `npm ci && npm run lint && npm run typecheck && npm run build`. Python 3.12, Node 24.
- 비밀값 검사(gitleaks 등) 추가. 키 없이 통과해야 한다.
- 완료 조건: PR에서 CI가 실제로 한 번 실행되어 통과. development.md 4단계를 '완료'로 갱신.

### WP0b Claude PR 1차 검토 🔒 (앱 설치·인증 Secret 등록은 사용자)
- GitHub Actions에서 C4 경로가 바뀐 PR에 Claude 검토를 실행하는 워크플로. `anthropics/claude-code-action@v1`(가능하면 커밋 SHA 고정)과
  공식 `code-review` 플러그인(`--comment`)을 쓰고, `on.pull_request.paths`로 C4 경로만 실행한다.
- 검토 기준은 AGENTS.md와 이 문서의 금지 사항. 검토 결과는 PR 코멘트이며 승인·병합 권한이 없다.
- Claude GitHub App은 설치됨(2026-11-19 사용자 확인). 사용자가 저장소 Secret에 아래 중 하나를 등록해야 동작한다.
  - `CLAUDE_CODE_OAUTH_TOKEN`: Claude 구독 토큰(`claude setup-token`으로 생성) → 입력 `claude_code_oauth_token`
  - `ANTHROPIC_API_KEY`: Claude Console API 키 → 입력 `anthropic_api_key`
  자동화는 Secret 값을 만들거나 요구하지 않는다. 어느 Secret을 쓸지는 PR에서 사용자에게 묻는다.
- 사용량 제한(토큰·Actions 시간 절약):
  - `claude_args`에 `--max-turns`로 대화 횟수 상한을 둔다. 값은 설정으로 분리하고 PR에 근거를 적는다.
  - job에 `timeout-minutes`를 둔다.
  - `concurrency: { group: claude-review-${{ github.event.pull_request.number }}, cancel-in-progress: true }`로
    같은 PR에 커밋이 연달아 올라오면 이전 검토를 취소한다.
  - Draft PR에서는 실행하지 않는다(`if: github.event.pull_request.draft == false`).
- 완료 조건: C4 경로를 건드린 시험 PR에서 검토 코멘트가 1회 달리고, 다른 경로만 바뀐 PR에서는 실행되지 않음.
  워크플로에 `--max-turns`, `timeout-minutes`, `concurrency`(cancel-in-progress), Draft 제외 조건이 있음을 PR에 기록한다.

### WP1 감별 지식베이스 테이블 🔓 (시드는 합성만, A1·A2 🔒)
- target-architecture.md §4의 `kb_*` 테이블과 Alembic 마이그레이션.
- 감별표 CSV 가져오기 명령: 열 검증, 관계 종류 5개 제한, 출처 없는 `risk_condition` 거부, 기본 `draft`.
- 완료 조건: 합성 감별표로 가져오기·재가져오기(버전 증가)·잘못된 행 거부 시험.

### WP2 사례 테이블 🔓
- `cases`, `case_photos`, `case_observations`, `case_candidates`, `case_confirmations`, `case_actions`, `case_followups`.
- 시스템 후보와 확인을 다른 테이블에 저장. 기존 낙관적 버전·이력 방식 재사용.
- 완료 조건: 시스템 후보가 확인 테이블로 들어가는 경로가 없음을 시험.

### WP3 규칙 도구 🔓 (관문 수치는 A6 🔒, 설정값)
- `rank_candidates`, 관문 1~5, `next_question`(남은 후보를 가장 잘 가르는 질문). `RULE_VERSION` 기록.
- 완료 조건: 전부 미확인 → 보류, 배제 단서 → 해당 후보만 제외, 모순 → 보류,
  단조성(관측→미확인 변경 시 후보가 줄지 않음) 속성 시험, `reviewed` 아닌 관계 무시.

### WP4 예보 보관·강우 사건·알림 🔓 (A4·A5 🔒, 설정값)
- 기존 `forecast.py`를 재사용해 발표를 `forecast_releases`에 보관하는 CLI 명령.
- `rain_events` 묶기, `alerts` 3유형, 사건 단위 중복 제거, 빈도 제한, 알림함 API. Push는 하지 않는다.
- ① 지역·시기 요약과 ② 강우 사건 알림을 생성한다. ③ 우리 밭 알림은 저장·응답 계약에 포함하며 생성은 WP9에서 연결한다.
- 완료 조건: 같은 사건에 발표 3개 → 알림 1개, 사건 내용 변경 시 갱신 1회, 조용한 시간 보류 시험. '공식 예측 아님' 필드.

### WP5 밭 위치·격자 🔓
- 밭 위치(서버 저장)와 기상청 격자 변환(기상청 공개 변환식, 출처 기록). LLM·로그에는 시·군과 격자만.
- 완료 조건: 알려진 좌표-격자 쌍 시험, 응답·로그에 정확한 좌표가 없는지 시험.

### WP6 사진 접수 🔓 (보관 정책 A7 🔒)
- 업로드 API: 형식·크기 제한, EXIF 제거, sha256, `uploads/`(Git 제외) 저장, 품질 상태 수동 입력.
- 부위·증상 문항 응답을 `case_observations`로 저장. 사진 모델 없음.
- 완료 조건: EXIF GPS가 있는 합성 이미지 → 저장본에 GPS 없음.

### WP7 조치 표시 🔓
- `get_reviewed_actions`: 검토된 조치와 원문 링크만. 약제는 공식 조회 경로 링크만 제공(D5 연동은 후속).
- 완료 조건: `draft` 관계의 조치가 노출되지 않음. 모든 노출 조치에 출처 URL.

### WP8 agent 계층 🔓 (B2 확정: OpenAI, 테스트는 가짜 공급자)
- 공급자 인터페이스, 가짜 구현, target-architecture.md §5 도구 스키마, 출력 검사.
- OpenAI 어댑터는 서버 `.env`의 `OPENAI_API_KEY`와 모델 설정값을 읽는다. 키가 없으면 가짜 구현 또는 규칙 결과 템플릿으로 동작한다.
- 완료 조건: 가짜 LLM이 목록 밖 약제·확정 표현·좌표를 출력하면 차단되는 시험. 기본 테스트의 실제 네트워크 호출 0.
  실제 호출 시험은 `live` 표시로 기본 제외하고 사용자가 로컬에서 실행한다.

### WP9 다음 시즌 우선순위·내 기록 알림 🔓 (A8·A8a 확정)
- 외부 확인 사례로 점검 항목 순서를 조정. 농가 판단·시스템 후보는 반영하지 않음.
- 밭 설정 `own_record_alerts`(기본 꺼짐)를 켜면 farmer 등급 기록으로 ③ 알림을 만들고 근거를 "내 기록 기반"으로 표시한다.
- 사용자 결정: 호출자가 지정한 직전 시즌 ID와 동일 밭의 명시적인 조치 ID를 사용한다. ③은 적격 사례당 한 번 생성하며 예보나 강우 사건과 독립적으로 조용한 시간을 적용한다.
- 완료 조건: 시스템 후보·farmer 기록만 있는 사례가 점검 순서를 바꾸지 않음, 설정이 꺼지면 내 기록 알림 0,
  켜면 알림의 근거 필드가 own_record이고 평가 지표 집계에서 빠지는 시험.

### WP10 사이버식물병원 CSV 가져오기 🔓 (코드 해석은 B7 🔒)
- CP949 CSV를 읽어 `data/local/` 기준 경로에서 가져오는 명령, 작목·증상분류별 개수 보고.
- 코드표가 오면 `kb_code_mappings`(system=plant119)에 연결. CSV는 커밋하지 않는다.
- 완료 조건: 합성 CP949 CSV로 개수·인코딩·중복 이미지번호 거부 시험.

### WP11 Capacitor 앱 껍데기 🔒 (B1a·B1b·B5)
- Next.js를 정적 출력으로 바꾼다. 현재 frontend에는 route handler·server action·동적 경로가 없어 가능하다.
  설정 전 `frontend/AGENTS.md` 지침대로 `node_modules/next/dist/docs/`의 정적 출력 문서를 먼저 읽는다.
- Capacitor 설정과 Android 프로젝트, 카메라 플러그인. Push 플러그인은 B1b 결정 후.
- 기기에서는 localhost가 기기 자신이다. `NEXT_PUBLIC_API_BASE_URL`은 기기가 접근할 수 있는 HTTPS 서버(B5),
  에뮬레이터 개발 시 호스트 주소를 쓴다. Capacitor WebView origin을 서버 `CORS_ORIGINS`에 추가한다.
- 사진은 업로드 전에 기기에서 줄이고 EXIF를 지운다(서버 WP6에서도 다시 지운다).
- 검증: `npm run build:android`로 정적 출력을 생성하고 `npx cap sync android`를 실행한다. 이번 PR은 자동 검사까지 진행하며 에뮬레이터의 `/health` 화면은 사용자 Android 환경에서 확인한다.

## 4. 자동화 공통 규칙
- AGENTS.md를 우선한다. 위험 임계값·병명·약제를 만들어 내지 않는다.
- 외부 API·LLM을 실제로 호출하지 않는다. 기존 fixture 방식의 가짜 응답을 쓴다. 실제 호출 시험은 `live` 표시로 기본 제외한다.
- PR 본문: 목적, 변경, 실행한 검사 명령과 결과, 미실행 이유, 남은 결정 항목 번호(A1 등).
- 문서 갱신: 기능이 생기면 architecture.md '현재 구현 범위'와 development.md에 반영한다.
