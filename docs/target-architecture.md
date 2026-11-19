# 목표 시스템 구조와 파이프라인

상태: 목표 설계. 아래 대부분은 **아직 구현되지 않았다.** 현재 구현은 [architecture.md](architecture.md)에 있다.
결정 근거는 [0002](decisions/0002-knowledge-and-agent.md), 작업 순서는 [codex-handoff.md](codex-handoff.md)를 따른다.
프런트엔드는 후속이며 이 문서는 백엔드 계약을 먼저 고정한다.

## 1. 시스템 구성

```mermaid
flowchart LR
  subgraph Client["휴대폰 앱 (Capacitor + Next.js 정적 출력)"]
    UI["화면·알림함<br/>사진 촬영·문항 응답"]
  end
  subgraph API["FastAPI"]
    R["REST 라우터"]
    AG["agent 계층<br/>LLM 호출·도구 실행"]
    RU["규칙 도구<br/>후보·보류·다음 질문·알림"]
    KB["감별 지식베이스"]
    CS["사례·상태"]
    PH["사진 접수<br/>EXIF 제거·크기 제한"]
  end
  subgraph Jobs["배치 작업 (CLI → 스케줄러)"]
    IN["수집: 기상청 예보·NCPMS·토양"]
    EV["강우 사건 묶기"]
    AL["알림 생성"]
  end
  DB[("PostgreSQL<br/>(로컬은 SQLite)")]
  FS[("사진 저장소<br/>Git 제외")]
  LLM["LLM 공급자<br/>(키는 서버 .env)"]
  EXT["공공 API<br/>기상청·NCPMS·농약등록"]

  UI --> R
  R --> AG --> RU
  RU --> KB
  RU --> CS
  R --> PH --> FS
  AG -. 이름·정확한 좌표 제외 .-> LLM
  IN --> EXT
  IN --> DB
  EV --> DB
  AL --> DB
  KB --- DB
  CS --- DB
```

## 2. 최종 파이프라인

```mermaid
flowchart TD
  A0["밭 등록<br/>작물·정식일·위치(서버만)·격자"] --> A1
  subgraph A["A. 사전 알림"]
    A1["예보 수집·발표 보관"] --> A2["강우 사건 묶기"]
    A2 --> A3{"알림 유형"}
    A3 -->|"①"| A4["지역·시기 안내<br/>요약, 공식 예측 아님 표시"]
    A3 -->|"②"| A5["사건 점검<br/>사건당 1회"]
    A3 -->|"③"| A6["우리 밭 알림<br/>외부 확인 사례 기반<br/>+ 설정 시 내 기록 기반(표시 구분)"]
  end
  A4 & A5 & A6 --> N["알림함 / Push"]
  N --> B1
  subgraph B["B. 증상 확인"]
    B1["사진 첨부 + 부위·증상 문항"] --> B2["단서 상태<br/>지지·반대·미확인·판독불가"]
    B2 --> B3["규칙: 관문 1~5"]
    B3 -->|부족| B4["재촬영 / 구분 질문 / 전문가 확인"]
    B4 --> B2
    B3 -->|통과| B5["후보 목록(확정 아님)<br/>+ 미확인 단서"]
  end
  B5 --> C1
  subgraph C["C. 조치와 경과"]
    C1["검토된 조치 + 원문 링크<br/>약제는 공식 조회 경로"] --> C2["했어요·나중에·모르겠어요"]
    C2 --> C3["진단 확인 등급 기록<br/>시스템·농가·외부"]
    C3 --> C4["경과 기록"]
  end
  C4 --> D1
  subgraph D["D. 다음 시즌"]
    D1["외부 확인 사례 조회"] --> D2["점검 항목·구역 우선순위"]
  end
  D2 --> A6
```

## 3. 백엔드 모듈 구성 (목표)

현재 `backend/app/`의 평평한 모듈은 유지하고, 새 기능부터 아래 패키지에 둔다. 한 번에 옮기지 않는다.

| 패키지 | 책임 | 외부 호출 |
|---|---|---|
| `app/knowledge/` | 엔터티·관계·출처·코드 매핑 모델, 감별표 CSV 가져오기·검증 | 없음 |
| `app/rules/` | `rank_candidates`, 관문, `next_question`, 알림 규칙. 순수 함수 + `RULE_VERSION` | 없음 |
| `app/cases/` | 사례·관측·후보·확인·조치·경과 저장과 상태 이력 | 없음 |
| `app/weather/` | 예보 수집(기존 `forecast.py` 재사용), 발표 보관, 격자 변환, 강우 사건 | 기상청 |
| `app/alerts/` | 알림 생성·중복 제거·빈도 제한·알림함 | FCM·APNs (후속) |
| `app/photos/` | 업로드, EXIF 제거, 크기·형식 검사, 저장 경로 | 없음 |
| `app/agent/` | 도구 스키마, LLM 공급자 인터페이스와 가짜 구현, 출력 검사 | LLM (가짜가 기본) |
| `app/sources/` | 원문 문단 적재, 범위 제한 검색 | 없음 (후속) |

## 4. 데이터 계약 초안

### 감별 지식베이스
| 테이블 | 주요 열 |
|---|---|
| `kb_sources` | id, title, url, publisher, published_at, collected_at, license |
| `kb_passages` | id, source_id, ordinal, text, locator |
| `kb_entities` | id(불변), kind(crop·part·clue·candidate·question·action), label, description, version |
| `kb_relations` | id, subject_id, relation, object_id, polarity(support·counter·exclude), strength(ordinal), scope_crop_id, passage_id, review_status(draft·reviewed·retired), reviewed_by, reviewed_at, version |
| `kb_code_mappings` | entity_id, system(ncpms·pesticide·plant119), code, note |

관계 종류는 5개로 고정한다: `applies_to`(후보→작물·부위), `has_clue`(후보→단서, polarity 포함),
`distinguished_by`(후보→질문), `treated_by`(후보→조치, 조치→출처는 passage로), `risk_condition`(후보→조건, 출처 필수).
조건 엔터티는 `clue`로 저장하고 관계 종류로 관측 단서와 구분한다.
`review_status = reviewed`만 화면과 판단에 쓴다.

### 사례
| 테이블 | 주요 열 |
|---|---|
| `cases` | id, farm_id, season, opened_at, status, rule_version, kb_version |
| `case_photos` | id, case_id, part_entity_id, stored_path, sha256, quality(ok·retake·unreadable), exif_stripped |
| `case_observations` | id, case_id, clue_id, state(support·counter·unknown·unreadable), source(farmer·photo_model), photo_id |
| `case_candidates` | case_id, candidate_id, rank, decision(shown·held), gate_reason — 시스템 산출, 확인과 섞지 않음 |
| `case_confirmations` | case_id, candidate_id, grade(farmer·extension_center·lab), confirmed_at, note |
| `case_actions` | case_id, action_id, status(done·later·unsure), version, 이력 |
| `case_followups` | case_id, observed_at, outcome, note |

### 기상·알림
| 테이블 | 주요 열 |
|---|---|
| `forecast_releases` | id, grid_nx, grid_ny, issued_at, fetched_at, payload_digest, summary(JSON) |
| `rain_events` | id, grid, start_at, end_at, first_release_id, last_release_id, status(forecast·passed·cancelled) |
| `alerts` | id, farm_id, type(regional·event·farm), basis(forecast·confirmed_case·own_record), event_id, rule_version, created_at, delivered_at, response(needed·not_needed·null) |
| `farm_settings` | farm_id, own_record_alerts(기본 false), quiet_hours, version |

강우 사건을 나누는 간격은 **묶기 설정값**이며 위험 임계값이 아니다. 설정 파일에 두고 문서화한다.

## 5. agent 도구

| 도구 | 입력 | 출력 | 결정성 |
|---|---|---|---|
| `get_farm_context` | farm_id | 작물, 생육 단계, 시·군, 격자 | 결정적 |
| `get_weather_summary` | farm_id | 강우 사건, 발표 시각, 공식 예측 아님 표시 | 결정적 |
| `rank_candidates` | case_id | 후보, 관문 결과, 미확인 단서 | 결정적 |
| `next_question` | case_id | 질문 1개와 이유 | 결정적 |
| `get_reviewed_actions` | candidate_id | 검토된 조치와 출처 링크 | 결정적 |
| `search_sources` | query, crop, candidate | 원문 문단과 출처 (없으면 확인되지 않음) | 결정적 |
| `update_case` | case_id, 서버가 서명한 관측 초안, 사용자 확인 | 관측 ID, 사례 관측 버전 | 결정적 |

LLM 출력 검사(테스트로 고정):
- `get_reviewed_actions`에 없는 조치·약제명·희석배수 → 차단
- '~병입니다' 같은 확정 표현 → 차단
- 요청 본문의 이름·정확한 좌표 → 차단
- LLM 실패 시 도구 결과를 템플릿으로 그대로 표시

WP8의 `update_case`는 사용자가 확인한 증상 관측만 추가한다.
후보·진단 확인·조치 상태와 지식 변경은 이 경로에서 수행하지 않는다.

## 6. 판단 관문

1. 사진 품질: 감별에 필요한 부위가 판독 불가 → 재촬영
2. 확보율: 상위 후보를 가르는 단서 확보율 미달 → 구분 질문
3. 모순: 상위 후보에 강한 지지와 강한 반대 공존 → 보류
4. 사진↔답변 불일치 → 확인 질문
5. 범위 밖 또는 질문 소진 후 미달 → 전문가 확인

관문 수치는 설정값이며, 검증 세트로 정하기 전까지 보수적 값(보류 쪽)을 쓴다.
미확인 단서는 점수에 0이고, 후보를 제외하지 않는다(단조성 시험).
부재를 명시한 반대 관측은 단서 확인으로 집계하되 점수의 방향을 뒤집지 않는다.
감별표의 지지·반대·배제 관계는 존재가 관측된 단서에 적용하며, 같은 단서의 존재와 부재가 함께 기록되면 보류한다.

## 7. 모바일 앱 경계
- Capacitor가 Next.js 정적 출력을 감싼다. 화면은 서버 렌더링에 의존하지 않고 FastAPI만 호출한다.
- 기기 기능: 카메라(`@capacitor/camera`), Push(`@capacitor/push-notifications`, FCM·APNs), 오프라인 기록은 후속.
- 서버는 기기에서 접근 가능한 HTTPS 주소가 필요하다(배포 B5). 인증(B4) 없이 외부 공개하지 않는다.

## 8. 평가와 로그
- 규칙 단위 시험, 단조성 시험, 오인식 주입 시험은 합성 데이터로 CI에서 실행한다.
- 현장 확인 사례 평가는 외부 확인 사례가 생긴 뒤 별도 실행한다.
- 지표: 선행 시간, 헛알림(비 적중과 농가 '필요 없었음' 분리), 후보 포함률, 보류 없이 틀린 비율, 근거 없는 조치 노출(목표 0), 우선순위 변화.
- 로그에 키·이름·정확한 좌표·사진 원본을 남기지 않는다.
