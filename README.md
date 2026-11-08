# 밭의단서 · Field's CLUE

병해충 원인 점검과 재발 방지를 돕는 농가용 AI 에이전트.
첫 MVP는 **노지 고추 농가의 고추 탄저병**을 대상으로 한다.

원인을 확정하기보다 기상·토양·관리 이력에서 겹친 조건과 추가 확인 사항을 보여 준다.
밭 등록 → 일상 기록 → 증상·진단 기록 → 원인 점검 → 조치 추적 → 다음 시즌 예방으로 이어진다.

## 현재 상태

기본 문서와 Git 설정을 준비하는 단계다. 실행 가능한 앱, CI, ship 자동화는 아직 없다.
예정 기술은 Next.js PWA + FastAPI + PostgreSQL(PostGIS·pgvector)이다.
패키지 버전과 배포 서비스는 다음 구현 단계에서 확정한다.

## 먼저 읽기

- [에이전트 작업 지침](AGENTS.md)
- [MVP 범위와 미정 사항](docs/scope.md)
- [시스템 구조](docs/architecture.md)
- [개발 순서와 GitHub 설정](docs/development.md)
- [설계 결정 기록](docs/decisions/0001-foundation.md)

## 핵심 원칙

- 위험 판단은 검증된 규칙과 공식 데이터가 담당한다.
- LLM은 기록 구조화·확인 질문·검색 근거 설명을 담당하며 약제를 선택하지 않는다.
- 공식 예측과 기상 기반 자체 점검을 구분한다.
- 출처·수집 시각·지역 해상도·누락 여부를 남긴다.
- 키와 실농가 개인정보는 커밋하지 않는다. LLM에는 이름과 정확한 좌표를 보내지 않는다.

## 작업 흐름

작업 브랜치 → 변경 및 검증 → PR → 검토 → main에 squash 병합.
브랜치 예: `chore/project-foundation`, `feat/farm-registration`.

현재 설치·실행·테스트 명령은 없다. 실제 코드와 함께 추가한다.
자동 병합·배포는 별도로 구현하고 검증하기 전까지 사용하지 않는다.

## 기획 자료

- [Notion 프로젝트](https://app.notion.com/p/40ed3865ed9f80bb99cef67d7eac453e)
- 사용자 제공 기획서: 밭의단서(유수환).pdf
- 개발 절차 참고: lumi-wellness-agent BE·FE 저장소

기획서의 통계·병해 조건과 외부 API의 이용 가능 여부는 구현 전에 원출처로 검증한다.
