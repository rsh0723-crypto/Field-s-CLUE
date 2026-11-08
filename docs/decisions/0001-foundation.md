# 0001 — 초기 개발 토대

날짜: 2026-11-08
상태: 초기 작업 기준. 미정 항목은 docs/scope.md에 기록한다.

## 근거
사용자 제공 밭의단서 기획서와 Notion의 수정 파이프라인을 참고했다.
LUMI BE·FE의 문서·공통 자동화 명세·도구별 어댑터 분리 방식을 참고했다.
LUMI 소스와 서비스별 설정을 복사하지 않았다.

## 결정
- 한 저장소에서 backend/와 frontend/를 구분해 시작한다.
- FastAPI와 Next.js PWA를 예정 스택으로 문서화한다.
- 규칙 엔진과 LLM 설명을 분리한다.
- MVP의 상태 추적은 상태 테이블로 시작한다.
- 첫 변경은 문서와 Git 설정에 한정한다.
- CI와 ship은 실제 실행 명령이 생긴 뒤 연결한다.
- 자동 병합·배포는 초기 ship 완료 범위에 포함하지 않는다.

## 영향
초기에 별도 저장소 간 계약 동기화 부담을 줄인다.
패키지 버전, 인증, DB·배포 공급자는 후속 구현에서 정해야 한다.
PDF의 수치 조건은 검증된 위험 예측 규칙으로 간주하지 않는다.

## 출처
- https://app.notion.com/p/40ed3865ed9f80bb99cef67d7eac453e
- 사용자 첨부: 밭의단서(유수환).pdf
- https://github.com/lumi-wellness-agent/lumi-wellness-agent-be
- https://github.com/lumi-wellness-agent/lumi-wellness-agent-fe
