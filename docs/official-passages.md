# 공식 원문 문단과 출처 적재 · 제출 3단계

고추 탄저병 공식 원문을 문단과 출처로 보관하고, 화면에서 **원문 참고 열람**으로 보여 준다.
공식 문서 적재는 전문가 검토가 아니다. 적재한 문단은 검토된 관계·후보 순위·조치 조회·LLM 입력에 쓰지 않는다.
코드 병합·배포·운영 DB 마이그레이션과 적재 명령은 사람이 실행한다.

## 자료 확보 상태 (2026-11-21)

| 후보 | 확인 결과 | 적재 상태 |
| --- | --- | --- |
| 농사로 고추 병해충 (rda.go.kr `no=1185`) | 개발 환경 네트워크 정책으로 접근 차단. 내용·이용 조건 미확인 | 미적재. 원문 필요 |
| 농림수산식품교육문화정보원 병해충 정보 파일 (data.go.kr 15122567) | 같은 이유로 접근 차단. 파일 형식·이용허락범위 미확인 | 미적재. 파일 필요 |
| NCPMS 고추 탄저병 상세 (sickKey D00000195) | HTTPS 수집은 이전에 404. 운영 DB 점검표에 이전 확보 본문의 증상·발생생태 두 필드가 있음 | `extract-checklist`로 운영 DB에서 바로 적재 가능 |

링크 제목으로 내용을 추정하거나 본문을 만들어 넣지 않았다. 저장소에는 실제 원문을 커밋하지 않는다(이용 조건 미확인).
NCPMS 점검표 본문은 HTML 태그를 제거한 텍스트이며 원 수집 시각은 미상이다. 방제방법 필드는 점검표에 없으므로
방제 문단은 원본 NCPMS 상세 JSON이나 농사로 원문을 사용자가 제공해야 한다.

## 저장 계약

기존 `kb_sources`·`kb_passages`를 재사용하고 마이그레이션 `0011_reference_sources`로 `kb_reference_sources`만 추가한다.
기존 표·행은 바꾸지 않는다. 이 표에 등록된 출처만 공식 원문 참고로 조회된다.

| 항목 | 저장 위치 | 모르면 |
| --- | --- | --- |
| 출처 URL·제목·제공기관·이용 조건 | `kb_sources` | 이용 조건은 비울 수 없음. 미확인이면 `license_status=unconfirmed` |
| 문단 본문·위치(locator)·순번 | `kb_passages` (`{source_id}-P001`…) | — |
| 확보 방식·설명 | `kb_reference_sources.acquisition`, `acquisition_note` | — |
| 원문 수집 시각 | `kb_reference_sources.collected_at` | NULL → 화면 ‘확인되지 않음’ |
| 원자료 기준일(표기 그대로) | `kb_reference_sources.source_date` | NULL → 화면 ‘확인되지 않음’. 날짜를 추측해 변환하지 않음 |
| DB 적재 시각 | `kb_reference_sources.loaded_at` | 항상 기록. 최신 수집을 뜻하지 않음 |
| 내용 해시 | `content_sha256` (URL+문단 위치+본문) | 중복 적재 차단 |

`kb_sources.collected_at`은 기존 NOT NULL 열이라 수집 시각을 모르면 적재 시각을 넣는다.
화면·API는 `kb_reference_sources.collected_at`만 수집 시각으로 표시한다. `published_at`은 비워 둔다.

## 재적재·충돌

- 같은 ID·같은 내용·같은 메타데이터: `unchanged`, 쓰기 없음.
- 같은 ID에 다른 문단이나 메타데이터: 전체 거부. 기존 문단을 덮어쓰지 않는다. 새 ID(예: `_v2`)로 적재한다.
- 다른 ID에 같은 내용: 중복으로 거부한다.
- 감별표 CSV로 만든 기존 출처 ID, 합성 데모가 소유한 ID, `example.*`·`.invalid` 주소, 키 매개변수가 있는 URL, 미래 수집 시각은 거부한다.
- 한 출처는 한 트랜잭션으로 적재한다. 실패하면 아무것도 남지 않는다.

## 원문 파일 형식 (UTF-8 JSON)

```json
{
  "format": "fields-clue-official-passages/1",
  "source": {
    "id": "NONGSARO-PEPPER-1185-V1",
    "title": "원문에 표시된 제목 그대로",
    "url": "https://원문 주소",
    "publisher": "제공기관",
    "license": "원문에 표시된 이용 조건 또는 '이용 조건 미확인'",
    "license_status": "unconfirmed",
    "crop": "고추",
    "topic": "탄저병",
    "acquisition": "web_capture",
    "acquisition_note": "누가 어떤 방식으로 확보했는지",
    "collected_at": "2026-11-22T10:00:00+09:00",
    "source_date": null
  },
  "passages": [
    { "locator": "탄저병 > 방제방법 · 문단 1", "text": "원문 문단 그대로" }
  ]
}
```

`crop`·`topic`은 `app/knowledge/scopes.py`의 활성 분석 범위여야 한다(현재 고추·탄저병).
`acquisition`: `saved_copy`(이전 확보본), `web_capture`, `file_download`, `api_response`.
`collected_at`은 시간대가 있어야 하며 모르면 `null`. MVP 범위 밖 작물·병은 거부한다.

## Render Shell 운영 순서

PR 병합·Render 재배포 후 `backend` 디렉터리에서 실행한다. 외부 API·AI를 호출하지 않는다.

```bash
uv run --no-sync alembic upgrade head
uv run --no-sync alembic current
uv run --no-sync python -m app.knowledge.official_passages extract-checklist --farm-id "6e2c1ecc-18b0-4a80-a8b9-4f5e4caa2978" --out /tmp/ncpms-passages.json
cat /tmp/ncpms-passages.json
uv run --no-sync python -m app.knowledge.official_passages load /tmp/ncpms-passages.json
uv run --no-sync python -m app.knowledge.official_passages list
```

- `alembic current`는 `0011_reference_sources (head)`여야 한다. PR #40의 0010이 먼저 포함되어야 한다.
- `extract-checklist`는 DB를 바꾸지 않는다. `cat` 결과에서 문단이 점검표의 근거 원문과 같은지 사람이 확인한 뒤 `load`한다.
- 고정 합성 데모 밭 ID를 넣으면 거부한다. 원본 안동 밭 ID를 사용한다.
- 같은 명령을 다시 실행하면 `unchanged`다. 기존 밭·점검 응답·토양·합성 데모는 바뀌지 않는다.
- 이용 조건을 확인했다면 파일의 `license`·`license_status`와 `id`(새 ID)를 수정해 다시 적재한다.

원본 NCPMS 상세 JSON이 있으면 방제방법(`preventionMethod`)까지 포함한 파일을 만들 수 있다.
증상·발생생태·방제방법 외 필드(약제 방제·이미지 등)는 옮기지 않는다.

```powershell
py -3 -m uv run --project backend python -m app.knowledge.official_passages extract-ncpms data\local\ncpms-pepper-anthracnose-detail.json --out data\local\ncpms-passages.json
```

농사로·data.go.kr 원문은 위 JSON 형식으로 문단을 원문 그대로 옮긴 뒤 `load`한다. 사람이 원문을 대조한다.

## 조회와 화면

`GET /knowledge/references?q=` (읽기 전용, 체험자 허용, 200자 이하).
질문어(2글자 이상, 최대 10개)가 포함된 문단 수로 순위를 매긴다. 새 검색 의존성은 없다.

- `found`: 문단·출처·확보 방식·수집 시각·기준일·적재 시각·이용 조건.
- `not_found`: ‘근거 없음’. 출처를 만들어 내지 않는다.
- `empty`: 아직 적재된 공식 원문이 없음.
- 항상 `reviewed: false`, 검토 전 안내, 농약안전정보시스템 확인 링크를 포함한다.
- 출처의 `browsable`이 `false`인 기관 API 주소(NCPMS `npmsAPI/service`)는 링크로 만들지 않는다.
  키 없이 열면 오류가 나므로 식별용 주소와 안내 문구만 표시한다. 저장된 URL과 적재 자료는 바꾸지 않는다.

체험 화면의 4단계 **공식 원문 참고**에서 확인한다. 점검표의 ‘점검 근거’와 별도 영역이며
‘원문 참고 열람 · 전문가 검토 전’ 표시를 고정한다.

## 판단 경계

- 적재는 관계의 `review_status`를 바꾸지 않는다. 검토자·검토 시각을 만들지 않는다.
- `search_sources`·`get_reviewed_actions`·`rank_candidates`는 기존처럼 `reviewed` 관계만 사용한다.
  공식 문단을 연결한 관계라도 `draft`이면 판단·조치 경로에 나타나지 않는다(시험으로 고정).
- 합성 데모 출처·문단은 `demo_seed_rows` 등록으로 원문 참고 목록에서 제외한다.
- 약제·희석배수·살포 간격은 원문 문단 그대로만 보이며 LLM이 생성하지 않는다. 등록 정보와 라벨 확인 경로를 함께 표시한다.

## 검증

```powershell
py -3 -m uv run --project backend pytest backend/tests/test_official_passages.py
```

합성 원문으로 메타데이터·미상 날짜 보존, 재적재·충돌·중복, 잘못된 출처 거부, 순위·근거 없음·빈 상태,
판단 경로 미연결, 합성 데모 제외, 점검표 추출의 읽기 전용성과 응답 보존, NCPMS 필드 제한, CLI, 체험자 읽기 전용,
0010→0011 업그레이드의 기존 자료 보존을 확인한다. 실제 공식 원문·운영 DB·외부 API는 시험에서 사용하지 않는다.

## 2026-11-22 원본 자료 반영

사용자가 원본 자료(프로토타입 `data/` 폴더 zip, D4 CSV)를 제공했다. 원본은 커밋하지 않고 고른 문단만
[`backend/data/official/`](../backend/data/official/README.md)에 적재 파일로 둔다.

- 이용 조건: D4는 공공데이터포털 이용허락범위 **공공누리 제1유형(출처표시) · CC BY**(사용자 화면 확인).
  NCPMS는 사용자가 대회 시연 용도 이용을 확인했다(이용약관 원문은 대조하지 않음). 두 출처 모두 `license_status=confirmed`.
- `extract-d4`: D4 CSV(열 `정렬번호·병충해명·특징·발생시기 내용·등록일자`)에서 병충해명에 병이 들어 있고
  **본문에 작물명이 적힌 행만** 옮긴다. 작물 열이 없어 다른 작물의 같은 병명 행이 섞여 있기 때문이다. 제외한 행 수를 출력한다.
- `extract-ncpms --license`: 확인한 이용 조건 문구를 넣고 `confirmed`로 만든다.
- 비교 대상: `scopes.py`의 `role="comparison"` 범위(고추·역병)는 원문 적재·비교 인용만 한다. 판단·진단 대상이 아니다.
  질문 답변에서는 분석 대상 원문 뒤에 "비교 대상 · 역병 ·" 표시로 나온다.
- `retire <출처ID> --reason`(마이그레이션 `0014_reference_retired`): 대체된 출처를 검색에서 숨긴다. 삭제하지 않고 `list`에는 남는다.
  같은 내용을 다른 ID로 다시 넣는 것은 계속 막는다.
- 시험: `tests/test_official_data.py`(합성 D4 CSV, 적재 파일 검증). 원본 폴더를 `FIELDS_CLUE_DATA_DIR`로 주면
  적재 파일이 원본에서 그대로 재생성되는지도 확인한다(원본은 내 PC에만).

