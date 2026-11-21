# 제출 리허설 체크리스트 · 2026-11-24

최종 제출은 **2026-11-25 22:00**, 필수 산출물은 서비스 URL https://field-s-clue.vercel.app 이다.
리허설은 **심사자와 같은 조건(새 브라우저, 로그인 없음)** 에서 처음부터 끝까지 실행한다.
각 항목은 결과(통과·실패·해당 없음)와 확인 시각을 남긴다. 운영 DB 명령은 사람이 Render Shell에서 실행한다.

## 0. 확정 사항 (2026-11-21 사용자)

- 마감: 2026-11-25 22:00. 필수 산출물: 서비스 URL. 영상·발표 자료는 사용자가 별도 요청한다.
- 평가 기준: 미공개. 공개되면 이 절에 추가한다.
- AI 기능: 심사 화면이 아닌 영상·발표 자료로 시연한다. 공개 체험자는 AI를 호출하지 않는다.
- Render: 유료 인스턴스로 전환했다(휴면 지연 대응). 첫 로딩 시간은 리허설에서 측정만 한다.

## 1. 배포 상태 (리허설 시작 전)

- [ ] GitHub main 최신 커밋 = Vercel Production 배포 커밋 = Render 배포 커밋
- [ ] 열린 PR 중 제출에 필요한 것은 병합, 나머지는 제출 후로 미룸
- [ ] Render Environment 이름만 확인(값은 열람·공유하지 않음):
  `DATABASE_URL`, `DEMO_AUTH_ENABLED=true`, `DEMO_PUBLIC_REVIEW_ENABLED=true`, `DEMO_ADMIN_PASSWORD`,
  `OPENAI_API_KEY`, `OPENAI_MODEL`, 기상청·카카오 키, CORS의 Vercel 주소
- [ ] Vercel Environment에는 `NEXT_PUBLIC_API_BASE_URL`만 있고 비밀값이 없음
- [ ] Render Shell(`backend`):

  ```bash
  uv run --no-sync alembic current
  uv run --no-sync python -m app.demo_fixture check
  uv run --no-sync python -m app.knowledge.official_passages list
  ```

  기대: `0011_reference_sources (head)`, `missing_rows` 0, NCPMS 출처 1개·문단 2개
- [ ] OpenAI 콘솔 크레딧 잔액이 남아 있고 자동 충전이 꺼져 있음
- [ ] GitHub Actions 최근 main 실행(린트·테스트·빌드·비밀값 검사) 통과

## 2. 심사자 흐름 — PC 새 시크릿 창

하단 탭: Today(오늘) · Record(기록) · Clue(단서 대화) · Inbox(알림함) · My Farm(내 밭).

- [ ] https://field-s-clue.vercel.app 첫 로딩 시간 기록: ____초
- [ ] 읽기 전용 체험으로 들어가 위쪽 밭 선택에서 고정 합성 데모 밭이 선택됨
- [ ] Today: 점검표와 ‘점검 근거 보기’(NCPMS 원문·이전 확보 본문 안내·오래된 예보 안내)
- [ ] Record: 작업 기록과 2025·2026 합성 사례, 판단 보류 후보, "합성 · 실제 기관 확인 아님"
- [ ] Clue: 단서 대화가 체험자에게 어떻게 보이는지 확인(기록 초안 요청은 POST라 체험자는 403일 수 있음.
      오류 대신 안내 문구가 보여야 함). ‘사진으로 남기기’가 없음(PR #53)
- [ ] Clue → ‘공식 원문 참고’: 문단 2개, 수집 시각·기준일 "확인되지 않음", 검토 전 표시,
      API 주소는 링크가 아님, `과실` → 결과, `없는말` → "근거 없음"
- [ ] Inbox: 알림 목록과 근거
- [ ] My Farm: 지역 토양(지역 통계·단위·출처, 밭 실측 아님 안내), 예보 격자
- [ ] 각 탭에서 새로고침(F5) 후 세션·선택 밭 유지, 로그아웃 후 재체험
- [ ] 변경 버튼·업로드 폼이 보이지 않음. 빈 화면·영문 오류·무한 로딩 없음

## 3. 심사자 흐름 — 휴대폰

- [ ] Android·iPhone 중 가능한 기기에서 2번과 같은 순서, 하단 탭 터치 영역
- [ ] 가로 스크롤 없음, 글자·버튼 크기, 원문 문단 줄바꿈
- [ ] 모바일 데이터(와이파이 끔)에서도 접속

## 4. 관리자 확인 (짧게, 합성 자료만)

- [ ] 관리자 로그인 성공, 잘못된 비밀번호는 거부
- [ ] 점검 응답 하나를 바꿨다가 원래 상태로 되돌림(데모 자료를 바꾼 채로 두지 않음)
- [ ] 필요하면 AI 미리보기 1회: 응답 `mode=model` ([방법](fixed-demo.md#2026-11-21-운영-ai-호출-검증-사람이-실행))
- [ ] 로그아웃

## 5. 보안·개인정보

- [ ] 체험자 세션의 POST·PATCH·DELETE 요청은 403, 로그인 없는 `/docs` 는 401
- [ ] 브라우저 개발자 도구 Network·Console에 API 키·비밀번호·정확한 좌표가 없음
- [ ] 화면·README·영상에 실농가 이름·정확한 좌표·원본 사진·키가 없음

## 6. 제출물

- [ ] README의 제출 데모 절차·현재 상태·한계가 실제 동작과 일치
- [ ] (요건에 있으면) 데모 영상: 심사자 흐름 + 관리자 AI 호출 + 한계 설명
- [ ] (요건에 있으면) 발표 자료·보고서: 규칙 판단과 AI 설명 분리, 출처·미상 표시, 합성 자료 구분
- [ ] 제출 양식의 URL을 복사해 새 창에서 한 번 더 연다

## 7. 실패 시 대응

- 화면이 안 열림: Vercel Deployments에서 직전 정상 배포를 **Promote to Production**.
- API 오류·503: Render Logs 확인 → Events에서 직전 정상 배포로 **Rollback**. DB는 그대로다.
- 고정 데모 누락: `demo_fixture check` 결과 확인. 기존 행을 지우거나 덮어쓰는 명령은 실행하지 않는다.
- AI 실패: 화면 흐름과 무관하다. 크레딧·키 권한·모델 이름을 확인한다.
- 리허설에서 고친 것은 PR로 병합하고 같은 체크리스트를 다시 실행한다.

## 8. 제출 후

- [ ] 심사 기간에는 main 병합·재배포·DB 마이그레이션을 멈춘다(긴급 수정 제외).
- [ ] 키 사용량과 Render·Vercel 상태를 하루 한 번 확인한다.

## 범위 밖 (제출 전 필수 아님)

사진 영구 저장, 방제방법·농사로·data.go.kr 원문, A1·A2 감별 검토, 기기 Push, 평가셋, 하이브리드 검색,
리플레이 모드, 과거 관측 비교. 상세는 [고정 데모](fixed-demo.md)와 [공식 원문](official-passages.md)의 남은 사항을 따른다.
