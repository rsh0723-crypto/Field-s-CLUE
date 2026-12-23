<div align="center">

<img src="frontend/src/app/icon.svg" width="96" alt="밭의단서 앱 아이콘">

# 밭의단서 · Field's CLUE

**본 모습을 말하면, 검토된 지식으로 '무슨 병일 수 있는지' 짚어 주는 고추 농가용 AI 에이전트**

AI는 단서를 찾고, 판단은 검토된 지식과 규칙이 합니다. 확진하지 않고, 약 용량을 지어내지 않습니다.

[![Project CI](https://github.com/rsh0723-crypto/Field-s-CLUE/actions/workflows/ci.yml/badge.svg)](https://github.com/rsh0723-crypto/Field-s-CLUE/actions/workflows/ci.yml)
![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![Next.js 16](https://img.shields.io/badge/Next.js-16-000000?logo=nextdotjs&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-Supabase-4169E1?logo=postgresql&logoColor=white)
![Capacitor](https://img.shields.io/badge/Android-Capacitor-119EFF?logo=capacitor&logoColor=white)

[**라이브 데모**](https://field-s-clue.vercel.app) · [해커톤 시연](docs/hackathon-demo.md) · [평가 결과](#-평가-결과) · [빠른 시작](#-빠른-시작) · [문서](#-문서-지도)

</div>

<table>
  <tr>
    <td align="center" width="33%"><img src="docs/evaluation/screens/photo-check.png" width="240" alt="사진을 올리면 AI가 보이는 단서를 제안하고 사람이 있음·없음·모름으로 확인하는 화면"></td>
    <td align="center" width="33%"><img src="docs/evaluation/screens/photo-check-result.png" width="240" alt="확인한 단서로 규칙이 '탄저병 의심'을 보이고 원인과 기록 버튼을 보여 주는 화면"></td>
    <td align="center" width="33%"><img src="docs/evaluation/screens/summary-card.png" width="240" alt="확인한 단서, 규칙 판정, 그날 예보를 담은 증상 기록 요약 카드"></td>
  </tr>
  <tr>
    <td align="center"><b>① 말하거나 찍으면</b><br>AI가 보이는 단서를 제안하고<br>사람이 있음·없음·모름으로 확인</td>
    <td align="center"><b>② 규칙이 판단하면</b><br>'○○병 의심'(확진 아님)과<br>공식 원문의 원인·관리</td>
    <td align="center"><b>③ 기록해 두면</b><br>그날 예보와 함께 남기고<br>비슷한 날씨가 오면 알림</td>
  </tr>
</table>

<sub>화면은 평가용 합성 밭과 합성 사진으로 찍었습니다. 실제 농가 자료가 아닙니다.</sub>

---

## 🌱 왜 만들었나

- 처음 농사짓는 사람은 열매의 작은 자국이 **무슨 병인지, 무엇을 해야 하는지** 알기 어렵습니다.
- 그렇다고 AI에게 바로 물으면 **있지 않은 병 이름**이나 **약 희석 배수**를 그럴듯하게 만들어 냅니다. 같은 질문에도 답이 매번 달라집니다.
- 밭의단서는 AI를 **눈**으로만 쓰고, 판단은 **공식 원문에 연결해 사람이 검토한 지식(관계표)과 규칙**이 맡습니다.

## ✨ 지금 할 수 있는 것

| | 기능 | 내용 |
| --- | --- | --- |
| 🔍 | **증상 확인 (Clue)** | NCPMS가 고추에 제공하는 병 25개. 공식 원문 문단에 연결해 검토한 관계 229개로만 판정합니다. 단서가 여러 병에 겹치면 보류하고, 가장 잘 나누는 단서 하나를 더 묻습니다 |
| 📷 | **사진 확인** | 사진에서 AI가 보이는 단서를 고르면 사람이 확인합니다. 사진만으로 병명을 정하지 않습니다 |
| 🦠 | **바이러스병 묶음** | 증상으로 종류를 가를 수 없는 병 5개는 '바이러스병 의심'으로 묶고, 원문이 방제하라고 적은 매개충(진딧물·총채벌레)의 등록 약제를 보입니다 |
| 🔁 | **비슷한 병** | 같은 단서 → 같은 부위 순서로 헷갈리기 쉬운 병 3개와 이유를 보입니다 |
| 💬 | **자유 질문** | 공식 원문·검토된 지식·예보·내 기록을 인용해 답합니다. 근거가 없으면 '모른다'고 답합니다 |
| 💊 | **등록 약제** | 농약안전정보시스템의 등록 정보를 계통별로 **그대로** 보입니다. 추천·선택은 하지 않습니다 |
| 🌦️ | **기록·날씨 알림** | 증상 기록에 그날 3일 예보를 남기고, 비슷한 날씨가 예보되면 알림함으로 알립니다(공식 예측 아님) |
| 🧪 | **내 밭 비료** | 작물별 표준 사용량과 필지 토양검정 기반 공식 비료 처방(노지·시설)을 보입니다 |

해충·생리장해는 아직 범위 밖입니다([0006 결정](docs/decisions/0006-all-pepper-diseases.md)).

## 🧭 어떻게 동작하나

```mermaid
flowchart LR
    U["👩‍🌾 농민<br>문장 · 사진"] --> A["🤖 AI<br>보이는 단서 후보 고르기"]
    A --> H["✅ 사람이 확인<br>있음 · 없음 · 모름"]
    H --> R["⚖️ 규칙 엔진"]
    KG[("📚 지식그래프<br>검토된 관계 229개")] --> R
    R --> J["○○병 의심 (확진 아님)<br>판정 보류 · 한 가지 더 묻기"]
    J --> O["📄 공식 원문<br>원인 · 관리"]
    J --> P["💊 등록 약제<br>계통별 그대로"]
    J --> W["🌦️ 기록 + 비슷한 날씨 알림"]
```

| 누가 | 하는 일 | 하지 않는 일 |
| --- | --- | --- |
| **AI** (OpenAI Responses API) | 문장·사진에서 목록에 있는 단서 번호 고르기, 질문 도구 선택, 근거 인용 설명 | 병명 판정, 약 이름·희석 배수 만들기, 확진 |
| **규칙 + 지식그래프** | 사람이 확인한 단서로 '의심'·보류·추가 질문 결정 | 검토되지 않은 관계 사용 |
| **사람** | 단서 확인, 관계 검토 | — |

AI 답에 병명·약 이름이 들어가거나 목록 밖 단서를 고르면 서버가 거부하고 규칙 응답으로 대신합니다.

## 📊 평가 결과

모든 평가는 합성 문장과 합성·직접 찍은 사진으로 했으며 실제 농가 자료가 아닙니다. 자세한 표와 바꾼 이유는 [평가 이력](docs/evaluation/history.md)과 [개선 기록](docs/evaluation/improvement-log.md)에 있습니다.

**같은 AI, 지식그래프 있음 vs 없음** ([kg-history](docs/evaluation/kg-history.md) · 문장 66개 × 3번)

| 지표 | gpt-4o-mini<br>지식그래프 + 규칙 | gpt-4o-mini<br>AI에게 바로 묻기 | GPT-5.4<br>지식그래프 + 규칙 | GPT-5.4<br>AI에게 바로 묻기 |
| --- | :---: | :---: | :---: | :---: |
| 판정 일치 | **96%** | 14% | **89%** | 61% |
| 3번 물어도 같은 판정 | **96%** | 11% | **86%** | 68% |
| 단서 없을 때 '보류' | 86% | 10% | **90%** | 28% |
| 엉뚱한 병명 | **8건** | 171건 | **6건** | 73건 |
| 약 이름·희석 배수 | **0건** | 42건 | **0건** | 13건 |
| 확진·단정 표현 | **0건** | 6건 | **0건** | 5건 |

더 좋은 모델(GPT-5.4)로 바꾸면 AI에게 바로 묻는 방식도 나아지지만, 약 용량을 지어내거나 확진처럼 단정하는 답은 남습니다. 지식그래프를 거치면 두 모델 모두 0건입니다.

<sub>AI 단독의 병명은 글자로 채점해 같은 병을 다른 이름으로 부른 경우나, 흰가루병·진딧물처럼 이 앱 범위 밖 증상에 댄 이름도 틀린 것으로 셌습니다. 그래서 AI 단독 판정 일치는 낮게 잡혔을 수 있습니다. 반복 일관성·약 용량·단정 표현은 채점 방식과 상관없는 차이입니다.</sub>

**기능별 주요 숫자**

| 평가 | 결과 | 이력 |
| --- | --- | --- |
| 증상 문장 단서 찾기 (탄저병·역병, holdout 30) | 규칙 재현율 0% → **100%**, 판정 일치 33% → **100%** | [history](docs/evaluation/history.md) |
| 고추 병 전체 증상 문장 (30, 실제 AI) | 판정 일치 **97%**, 엉뚱한 병명 0 | [history](docs/evaluation/history.md) |
| 근거 없는 질문에 '모른다' (30) | 6% → **100%** | [ask-history](docs/evaluation/ask-history.md) |
| 사진 단서 (새 사진 10장, GPT-5.4) | 판정 일치 **90%**, 1장 약 7초 · 약 12원 | [photo-history](docs/evaluation/photo-history.md) |

## 🚀 빠른 시작

Python 3.12, Node.js 24, [uv](https://docs.astral.sh/uv/getting-started/installation/)가 필요합니다. **API 키 없이** 실행할 수 있고, 기본 DB는 로컬 SQLite입니다.

```bash
# 1. 의존성 설치 (저장소 루트)
uv sync --project backend --frozen
npm ci --prefix frontend

# 2. DB 준비 (기존 DB는 지우지 않고 새 마이그레이션만 적용)
uv run --directory backend alembic upgrade head

# 3. 서버 실행 (터미널 1)
uv run --directory backend uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

# 4. 화면 실행 (터미널 2)
npm run dev --prefix frontend
```

http://localhost:3000 에서 '서비스 서버와 연결되었어요'가 보이면 준비 끝입니다. API 문서는 http://localhost:8000/docs 에 있습니다.
환경변수·검사 명령·Android 빌드는 [개발 가이드](docs/development.md#설치와-실행)를 따릅니다.

## 🛠️ 기술 스택

<p align="center">
  <a href="https://www.python.org" target="_blank" rel="noreferrer"><img src="https://raw.githubusercontent.com/devicons/devicon/master/icons/python/python-original.svg" alt="Python" title="Python" width="40" height="40"/></a>
  <a href="https://fastapi.tiangolo.com" target="_blank" rel="noreferrer"><img src="https://raw.githubusercontent.com/devicons/devicon/master/icons/fastapi/fastapi-original.svg" alt="FastAPI" title="FastAPI" width="40" height="40"/></a>
  <a href="https://www.sqlalchemy.org" target="_blank" rel="noreferrer"><img src="https://raw.githubusercontent.com/devicons/devicon/master/icons/sqlalchemy/sqlalchemy-original.svg" alt="SQLAlchemy" title="SQLAlchemy" width="40" height="40"/></a>
  <a href="https://www.postgresql.org" target="_blank" rel="noreferrer"><img src="https://raw.githubusercontent.com/devicons/devicon/master/icons/postgresql/postgresql-original.svg" alt="PostgreSQL" title="PostgreSQL" width="40" height="40"/></a>
  <a href="https://supabase.com" target="_blank" rel="noreferrer"><img src="https://raw.githubusercontent.com/devicons/devicon/master/icons/supabase/supabase-original.svg" alt="Supabase" title="Supabase" width="40" height="40"/></a>
  <a href="https://www.sqlite.org" target="_blank" rel="noreferrer"><img src="https://raw.githubusercontent.com/devicons/devicon/master/icons/sqlite/sqlite-original.svg" alt="SQLite" title="SQLite" width="40" height="40"/></a>
  <a href="https://www.typescriptlang.org" target="_blank" rel="noreferrer"><img src="https://raw.githubusercontent.com/devicons/devicon/master/icons/typescript/typescript-original.svg" alt="TypeScript" title="TypeScript" width="40" height="40"/></a>
  <a href="https://react.dev" target="_blank" rel="noreferrer"><img src="https://raw.githubusercontent.com/devicons/devicon/master/icons/react/react-original.svg" alt="React" title="React" width="40" height="40"/></a>
  <a href="https://nextjs.org" target="_blank" rel="noreferrer"><img src="https://raw.githubusercontent.com/devicons/devicon/master/icons/nextjs/nextjs-original.svg" alt="Next.js" title="Next.js" width="40" height="40"/></a>
  <a href="https://capacitorjs.com" target="_blank" rel="noreferrer"><img src="https://raw.githubusercontent.com/devicons/devicon/master/icons/capacitor/capacitor-original.svg" alt="Capacitor" title="Capacitor" width="40" height="40"/></a>
  <a href="https://developer.android.com" target="_blank" rel="noreferrer"><img src="https://raw.githubusercontent.com/devicons/devicon/master/icons/android/android-original.svg" alt="Android" title="Android" width="40" height="40"/></a>
  <a href="https://vercel.com" target="_blank" rel="noreferrer"><img src="https://raw.githubusercontent.com/devicons/devicon/master/icons/vercel/vercel-original.svg" alt="Vercel" title="Vercel" width="40" height="40"/></a>
  <a href="https://github.com/features/actions" target="_blank" rel="noreferrer"><img src="https://raw.githubusercontent.com/devicons/devicon/master/icons/githubactions/githubactions-original.svg" alt="GitHub Actions" title="GitHub Actions" width="40" height="40"/></a>
</p>

| 영역 | 사용 |
| --- | --- |
| 화면 | Next.js 16 · React 19 · Capacitor(Android, 카메라·음성 입력) → Vercel |
| 서버 | FastAPI · SQLAlchemy · Alembic · uv → Render |
| 데이터 | PostgreSQL(Supabase), 로컬은 SQLite |
| AI | OpenAI Responses API (구조화 출력, 문장·사진 모델 분리) |
| 공공 데이터 | NCPMS 병해충 원문 · 기상청 단기예보 · 농약안전정보시스템 · 토양 정보 |
| 검사 | GitHub Actions: Ruff·pytest, ESLint·타입 검사·빌드, Gitleaks |

## 📁 폴더 구조

```text
Field-s-CLUE/
├─ backend/      FastAPI 서버 · 규칙 엔진 · 지식그래프 · 평가 도구 (app/evaluation)
├─ frontend/     Next.js 화면 · Android(Capacitor)
├─ docs/         설계 · 결정 기록(decisions/) · 평가 이력(evaluation/)
├─ scenario/     시연 흐름 자동 실행 스크립트
├─ prototypes/   초기 점검표 프로토타입
└─ scripts/      GitHub·Codex 보조 스크립트
```

## 🛡️ 지키는 원칙

- **판단은 규칙과 공식 데이터가** 합니다. AI는 단서 찾기·확인 질문·근거 설명만 합니다.
- **확진하지 않습니다.** 사람이 확인한 단서가 한 병만 가리킬 때 '○○병 의심'(확진 아님)을 보입니다.
- **약은 만들지 않습니다.** 공식 등록 정보를 그대로 보이고 라벨 확인을 안내합니다.
- **공식 예측과 자체 점검을 구분합니다.** 내 기록 기반 날씨 비교에는 '공식 예측 아님'을 표시합니다.
- **출처를 남깁니다.** 출처·수집 시각·지역 해상도·누락 여부를 기록합니다.
- **개인정보를 보내지 않습니다.** 키와 실농가 기록은 커밋하지 않고, AI에는 이름과 정확한 좌표를 보내지 않습니다.

## 🗺️ 문서 지도

| 처음이라면 | 설계를 보려면 | 개발하려면 |
| --- | --- | --- |
| [MVP 범위](docs/scope.md) | [시스템 구조](docs/architecture.md) | [개발 가이드](docs/development.md) |
| [해커톤 시연](docs/hackathon-demo.md) | [목표 구조](docs/target-architecture.md) | [에이전트 작업 지침](AGENTS.md) |
| [데모 접근·권한](docs/demo-access.md) | [고추 병 전체 확장 설계](docs/pepper-all-diseases.md) | [Claude·Codex 동시 작업](docs/agent-coordination.md) |
| [증상 확인](docs/symptom-check.md) | [설계 결정 기록](docs/decisions/) | [Codex 인수인계](docs/codex-handoff.md) |
| [자유 질문](docs/free-questions.md) | [관계 검토](docs/relation-review.md) | [데이터 확보 현황](docs/data-inventory.md) |
| [토양 기반 비료](docs/soil-fertilizer.md) | [농약 등록 정보](docs/pesticide-probe.md) | [다음 할 일](docs/next-steps.md) |

<details>
<summary><b>구현 상세 보기</b> (데모 운영·데이터 적재·자동 실행)</summary>

<br>

**데모**

- 서비스: https://field-s-clue.vercel.app (백엔드 Render, DB Supabase PostgreSQL)
- 첫 화면에서 **별명 + 숫자 4자리**로 들어간다(실명·연락처 없음). 내 밭을 만들면 기록·사진·질문을 저장할 수 있고, 공용 예시 밭은 읽기만 한다([권한](docs/demo-access.md)). 모든 요청에는 한도가 있다.
- 하단 탭: Today(오늘 요약·알림) · Record(기록) · Clue(질문·증상 확인) · Inbox(알림함) · My Farm(밭 꾸미기·위치·비료·알림 설정).
- 연결 안내가 보이면 잠시 후 다시 확인을 누른다(Render 첫 응답이 느릴 수 있다).

**현재 상태**

- Next.js 화면과 FastAPI 서버가 실행되고, 브라우저에서 `/health` 연결을 확인할 수 있다.
- Python 3.12·Node.js 24를 사용하며 의존성은 backend/uv.lock과 frontend/package-lock.json에 고정한다.
- 밭 등록·일상 기록·상태 이력을 SQLite 또는 PostgreSQL에 저장한다.
- 제출용 공용 데모는 [관리자 로그인·읽기 전용 체험·API 한도](docs/demo-access.md)로 보호한다.
- [심사용 체험 흐름](docs/guided-demo.md)은 저장된 기록·점검 근거·지역 토양을 파일 준비 없이 순서대로 보여 준다.
- [고정 합성 데모](docs/fixed-demo.md)는 기존 밭을 보존하면서 두 시즌 기록·사례를 반복 생성한다.
- [공식 원문 참고](docs/official-passages.md)는 NCPMS 고추 병 원문 문단과 출처를 적재해 보여 준다(병마다 `ncpms-pepper/`).
- [Clue 질문하기](docs/free-questions.md)는 질문을 공식 원문·검토된 지식·예보·기록 도구로 연결해 근거를 인용해 답한다.
- 저장한 NCPMS 상세·기상청 예보 JSON으로 근거가 있는 점검표를 생성하고 응답·이력을 DB에 저장한다. 프로토타입의 기존 응답 JSON도 처음 생성하는 점검에 이전할 수 있다.
- 저장한 배수등급·고추 토양적성 XML을 가져오면 지역 통계 분포를 참고 표로 확인할 수 있다.
- 서버의 기상청 키를 설정하면 ‘최신 예보로 갱신’ 버튼으로 예보를 수집하고 점검표를 갱신한다.
- 원본 JSON이 없는 새 PC는 [운영자용 초기 점검표 복구 명령](docs/checklist-recovery.md)으로 시작할 수 있다.
- 밭 위치는 [도로명·지번주소 검색](docs/farm-address.md)으로 선택하고 서버에서 좌표와 예보 격자로 변환한다.
- GitHub Actions에서 PR과 main 푸시의 린트·테스트·타입 검사·빌드·비밀값 검사를 실행한다.
- 작업 브랜치 push는 [Draft PR 자동 생성](docs/automatic-pr.md)과 CI를 실행한다. 검토·병합은 사람이 한다.
- Android 앱 껍데기와 카메라 미리보기 소스가 있다. 에뮬레이터 검증 절차는 [Android 로컬 개발](docs/development.md#android-로컬-개발)을 참고한다.
- [증상 확인](docs/symptom-check.md)은 증상 문장(+사진)에서 검토된 단서를 제안하고, 사람이 확인한 단서로 규칙 엔진이 가능성(확정 아님)·판단 보류·구분 질문을 보이며, 공식 원문의 관리 방법과 저장 예보를 함께 보여 준다. 저장하면 사례·관측·그날 예보 요약·기록이 남는다.
- [농약 등록 정보](docs/pesticide-probe.md)는 농약안전정보시스템 OpenAPI에서 운영자가 받은 병별·매개충별 스냅샷을 조회 시각과 함께 그대로 보여 준다. 추천·선택은 하지 않는다.
- 감별 지식은 공식 원문 문단에 연결한 관계표(탄저병·역병 30개 + 고추 병 전체 199개)를 운영자가 원문과 대조해 검토한 것만 판단에 쓴다([관계 검토](docs/relation-review.md)). 전문가 검토는 아니다.
- OpenAI(Responses API)는 질문 도구 선택·근거 인용 설명·보이는 단서 번호 선택만 한다. 인용이 근거와 맞지 않거나 형식이 틀리면 규칙 응답으로 대체한다. 관리자와 자기 밭의 방문자만 호출하고, 한도가 있다.
- 알림은 앱 내 알림함(지역 예보·강우 사건·사례)으로 제공한다. 기기 Push(FCM·APNs)는 구현하지 않았다(설정 화면은 ‘준비 중’).
- [비슷한 날씨 알림 자동 실행](docs/weather-pattern-job.md): 매일 06:20 KST GitHub Actions가 증상 기록 때 저장한 날씨와 새 3일 예보를 모든 밭에서 비교해 알림함에 넣는다(토큰 설정 필요, 내 기록 기반 비교·공식 예측 아님).
- [증상 확인 평가 리포트](docs/evaluation/symptom-eval.md): 합성 증상 문장(dev 36·holdout 30, 고추 병 전체 `--cases pepper`)으로 단서 제안(규칙·AI)·판정·안전장치를 잰다. `uv run --no-sync python -m app.evaluation.symptom_eval [--model] [--cases holdout] [--variant v0|v1] [--label 이름]`. 자유 질문이 근거 없을 때 ‘모른다’고 하는지는 `python -m app.evaluation.ask_eval`([이력](docs/evaluation/ask-history.md)).
- 사례 사진은 위치 정보(EXIF)를 지우고 Render 영구 디스크(`PHOTO_UPLOAD_DIR`)에 저장한다. 사진으로 병명을 판정하지 않는다.
- 위험 등급·병명 확정·약제 추천은 하지 않는다. 병별 기상 조건의 정량 임계값은 검증된 출처가 생길 때까지 쓰지 않는다.

</details>

## 🤝 작업 흐름

작업 브랜치 → 변경 및 검증 → PR → 검토 → main에 squash 병합. 자동 병합·배포는 하지 않습니다.
Claude·Codex가 함께 작업할 때는 [동시 작업 규칙](docs/agent-coordination.md)을 따릅니다.

## 📎 기획 자료

- [Notion 프로젝트](https://app.notion.com/p/40ed3865ed9f80bb99cef67d7eac453e)
- 사용자 제공 기획서: 밭의단서(유수환).pdf
- 개발 절차 참고: lumi-wellness-agent BE·FE 저장소

기획서의 통계·병해 조건과 외부 API의 이용 가능 여부는 구현 전에 원출처로 검증합니다.
