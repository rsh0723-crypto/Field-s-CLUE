# 밭의단서 · Field's CLUE

병해 원인 점검과 재발 방지를 돕는 농가용 AI 에이전트.
MVP는 **노지·시설 고추의 병 전체**(NCPMS가 고추에 제공하는 병 25개)를 대상으로 한다([0006](docs/decisions/0006-all-pepper-diseases.md)). 해충·생리장해는 범위 밖이다.

본 모습을 말하면 AI가 단서 후보를 고르고, 농민이 확인한 단서로 규칙이 **'○○병 의심'**(확진 아님)·판정 보류·한 가지 더 물을 단서를 정한다.
원인과 관리는 공식 원문 그대로, 약제는 농약 등록 정보를 계통별로 그대로 보인다. 기록한 날의 날씨와 비슷한 날씨가 다시 예보되면 알림함으로 알린다.
밭 등록 → 일상 기록 → 증상 확인(원인·관리) → 기록·알림 → 다음 시즌 예방으로 이어진다.

## 지금 할 수 있는 것 (2026-12-03)

| 기능 | 내용 |
| --- | --- |
| 증상 확인(Clue) | 고추 병 25개. 검토된 관계 229개(공식 원문 문단에 연결)로만 판정. 단서가 여러 병에 겹치면 보류하고 가장 잘 나누는 단서 하나를 더 묻는다 |
| 바이러스병 묶음 | 증상으로 종류를 가를 수 없는 5개 병(원문이 '바이러스'라고 적은 병)은 '바이러스병 의심'으로 묶는다. 원문이 방제하라고 한 진딧물·총채벌레의 등록 약제를 함께 보인다 |
| 비슷한 병 | 증상 먼저(원문이 '비슷하다'고 적은 쌍 → 같은 단서 → 같은 부위에서 비슷한 모습), 그다음 부위 순서로 3개와 이유를 보인다 |
| 자유 질문 | 공식 원문·검토된 지식·예보·내 기록을 인용해 답한다. 약 이름·희석배수는 만들지 않는다 |
| 기록·알림 | 증상 기록에 그날 3일 예보를 남기고, 비슷한 날씨가 예보되면 알림(내 기록 기반 비교, 공식 예측 아님) |
| 내 밭 비료 | 작물별 표준 사용량, 필지 토양검정 기반 공식 비료 처방(노지·시설) |

## 데모

- 서비스: https://field-s-clue.vercel.app (백엔드 Render, DB Supabase PostgreSQL)
- 첫 화면에서 **별명 + 숫자 4자리**로 들어간다(실명·연락처 없음). 내 밭을 만들면 기록·사진·질문을 저장할 수 있고, 공용 예시 밭은 읽기만 한다([권한](docs/demo-access.md)). 모든 요청에는 한도가 있다.
- 하단 탭: Today(오늘 요약·알림) · Record(기록) · Clue(질문·증상 확인) · Inbox(알림함) · My Farm(밭 꾸미기·위치·비료·알림 설정).
- 해커톤 시연(고추 병 3가지 한 이야기, 자동 실행 포함): [해커톤 시연](docs/hackathon-demo.md)
- 연결 안내가 보이면 잠시 후 다시 확인을 누른다(Render 첫 응답이 느릴 수 있다).

## 현재 상태

Next.js 화면과 FastAPI 서버가 실행되고, 브라우저에서 `/health` 연결을 확인할 수 있다.
Python 3.12·Node.js 24를 사용하며 의존성은 backend/uv.lock과 frontend/package-lock.json에 고정한다.
밭 등록·일상 기록·상태 이력을 SQLite 또는 PostgreSQL에 저장한다.
제출용 공용 데모는 [관리자 로그인·읽기 전용 체험·API 한도](docs/demo-access.md)로 보호한다.
[심사용 체험 흐름](docs/guided-demo.md)은 저장된 기록·점검 근거·지역 토양을 파일 준비 없이 순서대로 보여 준다.
[고정 합성 데모](docs/fixed-demo.md)는 기존 밭을 보존하면서 두 시즌 기록·사례를 반복 생성한다.
[공식 원문 참고](docs/official-passages.md)는 NCPMS 고추 병 원문 문단과 출처를 적재해 보여 준다(병마다 `ncpms-pepper/`).
[Clue 질문하기](docs/free-questions.md)는 질문을 공식 원문·검토된 지식·예보·기록 도구로 연결해 근거를 인용해 답한다.
저장한 NCPMS 상세·기상청 예보 JSON으로 근거가 있는 점검표를 생성하고 응답·이력을 DB에 저장한다.
프로토타입의 기존 응답 JSON도 처음 생성하는 점검에 이전할 수 있다.
저장한 배수등급·고추 토양적성 XML을 가져오면 지역 통계 분포를 참고 표로 확인할 수 있다.
서버의 기상청 키를 설정하면 ‘최신 예보로 갱신’ 버튼으로 예보를 수집하고 점검표를 갱신한다.
원본 JSON이 없는 새 PC는 [운영자용 초기 점검표 복구 명령](docs/checklist-recovery.md)으로 시작할 수 있다.
밭 위치는 [도로명·지번주소 검색](docs/farm-address.md)으로 선택하고 서버에서 좌표와 예보 격자로 변환한다.
GitHub Actions에서 PR과 main 푸시의 린트·테스트·타입 검사·빌드·비밀값 검사를 실행한다.
작업 브랜치 push는 [Draft PR 자동 생성](docs/automatic-pr.md)과 CI를 실행한다. 검토·병합은 사람이 한다.
Android 앱 껍데기와 카메라 미리보기 소스가 있다. 에뮬레이터 검증 절차는 [Android 로컬 개발](docs/development.md#android-로컬-개발)을 참고한다.
[증상 확인](docs/symptom-check.md)은 증상 문장(+사진)에서 검토된 단서를 제안하고, 사람이 확인한 단서로 규칙 엔진이 가능성(확정 아님)·판단 보류·구분 질문을 보이며, 공식 원문의 관리 방법과 저장 예보를 함께 보여 준다. 저장하면 사례·관측·그날 예보 요약·기록이 남는다.
[농약 등록 정보](docs/pesticide-probe.md)는 농약안전정보시스템 OpenAPI에서 운영자가 받은 병별·매개충별 스냅샷을 조회 시각과 함께 그대로 보여 준다. 추천·선택은 하지 않는다.
감별 지식은 공식 원문 문단에 연결한 관계표(탄저병·역병 30개 + 고추 병 전체 199개)를 운영자가 원문과 대조해 검토한 것만 판단에 쓴다([관계 검토](docs/relation-review.md)). 전문가 검토는 아니다.
OpenAI(Responses API)는 질문 도구 선택·근거 인용 설명·보이는 단서 번호 선택만 한다. 인용이 근거와 맞지 않거나 형식이 틀리면 규칙 응답으로 대체한다. 관리자와 자기 밭의 방문자만 호출하고, 한도가 있다.
알림은 앱 내 알림함(지역 예보·강우 사건·사례)으로 제공한다. 기기 Push(FCM·APNs)는 구현하지 않았다(설정 화면은 ‘준비 중’).
[비슷한 날씨 알림 자동 실행](docs/weather-pattern-job.md): 매일 06:20 KST GitHub Actions가 증상 기록 때 저장한 날씨와 새 3일 예보를 모든 밭에서 비교해 알림함에 넣는다(토큰 설정 필요, 내 기록 기반 비교·공식 예측 아님).
[증상 확인 평가 리포트](docs/evaluation/symptom-eval.md): 합성 증상 문장(dev 36·holdout 30, 고추 병 전체 `--cases pepper`)으로 단서 제안(규칙·AI)·판정·안전장치를 잰다. `uv run --no-sync python -m app.evaluation.symptom_eval [--model] [--cases holdout] [--variant v0|v1] [--label 이름]`. 버전별 점수는 [평가 이력](docs/evaluation/history.md), 바꾼 이유는 [개선 기록](docs/evaluation/improvement-log.md). 자유 질문이 근거 없을 때 ‘모른다’고 하는지는 `python -m app.evaluation.ask_eval`([이력](docs/evaluation/ask-history.md)).
사례 사진은 위치 정보(EXIF)를 지우고 Render 영구 디스크(`PHOTO_UPLOAD_DIR`)에 저장한다. 사진으로 병명을 판정하지 않는다.
위험 등급·병명 확정·약제 추천은 하지 않는다. 병별 기상 조건의 정량 임계값은 검증된 출처가 생길 때까지 쓰지 않는다.

## 먼저 읽기

- [고추 병 전체 확장 설계](docs/pepper-all-diseases.md) · [0006 결정](docs/decisions/0006-all-pepper-diseases.md) · [해커톤 시연](docs/hackathon-demo.md)
- [토양 기반 비료 안내](docs/soil-fertilizer.md) (표준 사용량·내 밭 토양검정·필지 비료 처방)

- [에이전트 작업 지침](AGENTS.md)
- [MVP 범위와 미정 사항](docs/scope.md)
- [시스템 구조](docs/architecture.md)
- [목표 구조와 최종 파이프라인](docs/target-architecture.md)
- [Codex 인수인계와 결정 항목](docs/codex-handoff.md), [로컬 Codex 자동 실행](docs/local-automation.md), [Claude·Codex 동시 작업 규칙](docs/agent-coordination.md)
- [데이터 확보·연결 현황](docs/data-inventory.md)
- [개발 순서와 GitHub 설정](docs/development.md)
- [설계 결정 기록](docs/decisions/0001-foundation.md), [감별 지식베이스와 agent 경계](docs/decisions/0002-knowledge-and-agent.md), [사실은 API·판단은 관계표·LLM은 설명](docs/decisions/0003-facts-judgment-explanation.md)
- [다음 할 일](docs/next-steps.md)

## 핵심 원칙

- 위험 판단은 검증된 규칙과 공식 데이터가 담당한다.
- LLM은 기록 구조화·확인 질문·검색 근거 설명을 담당하며 약제를 선택하지 않는다.
- 공식 예측과 기상 기반 자체 점검을 구분한다.
- 출처·수집 시각·지역 해상도·누락 여부를 남긴다.
- 키와 실농가 개인정보는 커밋하지 않는다. LLM에는 이름과 정확한 좌표를 보내지 않는다.

## 작업 흐름

작업 브랜치 → 변경 및 검증 → PR → 검토 → main에 squash 병합.
브랜치 예: `chore/project-foundation`, `feat/farm-registration`.

설치·실행·검증은 [개발 가이드](docs/development.md#설치와-실행)를 따른다. API 키 없이 실행할 수 있다.
자동 병합·배포는 별도로 구현하고 검증하기 전까지 사용하지 않는다.

## 기획 자료

- [Notion 프로젝트](https://app.notion.com/p/40ed3865ed9f80bb99cef67d7eac453e)
- 사용자 제공 기획서: 밭의단서(유수환).pdf
- 개발 절차 참고: lumi-wellness-agent BE·FE 저장소

기획서의 통계·병해 조건과 외부 API의 이용 가능 여부는 구현 전에 원출처로 검증한다.
