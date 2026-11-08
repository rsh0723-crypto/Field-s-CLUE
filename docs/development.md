# 개발 순서와 GitHub 설정

## 단계
1. 기본 토대(이번 변경): 문서, 에이전트 지침, Git 제외·줄바꿈, 환경변수 예시.
2. 실행 뼈대: backend/ FastAPI와 frontend/ Next.js, 버전·의존성 고정, 설치·실행 문서.
3. 첫 기능: 합성 데이터 기반 밭·기록과 상태 저장, 의미 있는 테스트.
4. CI: 로컬과 동일한 린트·타입 검사·테스트·빌드, 비밀값 검사.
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

## 환경변수
.env.example을 .env로 복사한 뒤 필요한 값만 로컬에서 입력한다.
현재는 앱이 없어 예시 변수를 읽지 않는다. 실제 코드 도입 시 이름을 맞춘다.
NEXT_PUBLIC_ 접두사 값은 브라우저에 공개되므로 비밀키를 넣지 않는다.
.gitignore는 이미 추적된 파일이나 유출된 키를 제거하지 않는다.
실농가 파일은 data/local/, uploads/, backups/ 등 제외 경로에 두고 테스트에는 합성 데이터를 쓴다.

## 검증 상태
아직 앱·테스트·CI가 없다. 설치나 실행 명령은 다음 단계에서 추가한다.
현재 확인 범위는 문서 연결, Git 제외 규칙, 줄바꿈과 커밋 내용이다.
