# 밭의단서 · Field's CLUE

병해충 원인 점검과 재발 방지를 돕는 농가용 AI 에이전트.
첫 MVP는 **노지 고추 농가의 고추 탄저병**을 대상으로 한다.

원인을 확정하기보다 기상·토양·관리 이력에서 겹친 조건과 추가 확인 사항을 보여 준다.
밭 등록 → 일상 기록 → 증상·진단 기록 → 원인 점검 → 조치 추적 → 다음 시즌 예방으로 이어진다.

## 제출 데모

- 서비스: https://field-s-clue.vercel.app (백엔드 Render, DB Supabase PostgreSQL)
- 첫 화면의 **데모 체험 시작 → 읽기 전용으로 체험하기**. 비밀번호 없이 저장된 합성 자료를 둘러본다.
- 하단 탭: Today(점검 근거) · Record(기록·합성 사례) · Clue(단서 대화·공식 원문 참고) · Inbox(알림함) · My Farm(지역 토양).
- 공개 체험은 읽기 전용이다. **내 밭 만들어 체험하기**(별명 입장)를 고르면 자기 밭에 기록·사진·질문을 저장할 수 있고, 공용 데모 밭은 읽기만 한다([권한](docs/demo-access.md#방문자-개인-밭-2026-11-23-마이그레이션-0015)). 모든 요청에는 한도가 있다.
- 연결 안내가 보이면 잠시 후 다시 확인을 누른다.
- 제출 점검표: [리허설 체크리스트](docs/submission-rehearsal.md)

## 현재 상태

Next.js 화면과 FastAPI 서버가 실행되고, 브라우저에서 `/health` 연결을 확인할 수 있다.
Python 3.12·Node.js 24를 사용하며 의존성은 backend/uv.lock과 frontend/package-lock.json에 고정한다.
밭 등록·일상 기록·상태 이력을 SQLite 또는 PostgreSQL에 저장한다.
제출용 공용 데모는 [관리자 로그인·읽기 전용 체험·API 한도](docs/demo-access.md)로 보호한다.
[심사용 체험 흐름](docs/guided-demo.md)은 저장된 기록·점검 근거·지역 토양을 파일 준비 없이 순서대로 보여 준다.
[고정 합성 데모](docs/fixed-demo.md)는 기존 밭을 보존하면서 두 시즌 기록·사례를 반복 생성한다.
[공식 원문 참고](docs/official-passages.md)는 고추 탄저병 원문 문단과 출처를 적재해 검토 전 참고 자료로 보여 준다.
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
사례 설명은 서버 규칙 결과를 기준으로 OpenAI(Responses API)가 설명 주제만 고르며, 실패하면 서버 템플릿으로 응답한다.
운영 URL에서 실제 호출과 분당 한도를 확인했다([기록](docs/fixed-demo.md#2026-11-21-운영-ai-호출-검증-사람이-실행)). 화면 버튼은 없고 관리자 API로 호출한다.
알림은 앱 내 알림함(지역 예보·강우 사건·사례)으로 제공한다. 기기 Push(FCM·APNs)는 구현하지 않았다.
위험 등급·병명 확정·약제 추천은 하지 않는다. 감별 후보와 위험 임계값은 전문가 검토 전까지 합성 값만 사용한다.
배포한 서버는 사례 사진 저장본을 영구 보관하지 않는다([한계](docs/fixed-demo.md#사진-저장-한계와-제출-범위-2026-11-21-사용자-결정)). 다른 외부 API 정기 수집과 ship은 후속 단계다.

## 먼저 읽기

- [에이전트 작업 지침](AGENTS.md)
- [MVP 범위와 미정 사항](docs/scope.md)
- [시스템 구조](docs/architecture.md)
- [목표 구조와 최종 파이프라인](docs/target-architecture.md)
- [Codex 인수인계와 결정 항목](docs/codex-handoff.md), [로컬 Codex 자동 실행](docs/local-automation.md), [Claude·Codex 동시 작업 규칙](docs/agent-coordination.md)
- [데이터 확보·연결 현황](docs/data-inventory.md)
- [개발 순서와 GitHub 설정](docs/development.md)
- [설계 결정 기록](docs/decisions/0001-foundation.md), [감별 지식베이스와 agent 경계](docs/decisions/0002-knowledge-and-agent.md), [사실은 API·판단은 관계표·LLM은 설명](docs/decisions/0003-facts-judgment-explanation.md)
- [다음 할 일 (11/23~25)](docs/next-steps.md)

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
