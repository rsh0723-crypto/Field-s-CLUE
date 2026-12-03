# 공식 원문 적재 파일 (고른 문단만)

원본 파일(NCPMS 상세 JSON, D4 CSV, 코드북 등)은 저장소에 넣지 않는다. 여기에는 원본에서
**고추 범위의 문단만 골라 출처와 함께 옮긴 적재 파일**만 둔다. 형식과 규칙은
[공식 원문 적재](../../../docs/official-passages.md)를 따른다.

| 파일 | 출처 | 범위 | 문단 | 이용 조건 |
| --- | --- | --- | --- | --- |
| `ncpms-pepper-anthracnose.json` | 농촌진흥청 NCPMS 병 상세(SVC05, sickKey D00000195) | 고추 · 탄저병(분석) | 12 (증상·발생생태·방제방법) | 사용자 확인(2026-11-22): 대회 시연 용도 이용. 이용약관 원문은 대조하지 않음 |
| `d4-pepper-anthracnose.json` | 농림수산식품교육문화정보원 병해충 정보(공공데이터포털 15122567, 2023-09-11) | 고추 · 탄저병(분석) | 2 (정렬번호 48) | 공공누리 제1유형(출처표시) · CC BY |
| `d4-pepper-phytophthora-blight.json` | 같은 D4 파일 | 고추 · 역병(**비교 대상**) | 4 (정렬번호 14·21) | 공공누리 제1유형(출처표시) · CC BY |
| `ncpms-pepper-phytophthora-blight.json` | NCPMS 병해충 상세 웹 화면(detailKey D00000198), 사용자가 복사(2026-11-23) | 고추 · 역병(비교 대상) | 6 (증상설명·발생환경·방제방법 4) | 탄저병 NCPMS와 같음. 병원체·화학적방제 칸은 옮기지 않음 |

D4 파일에는 작물 열이 없다. 본문에 "고추"가 적힌 행만 옮겼고, 같은 병명이라도 다른 작물 행
(탄저병 3행, 역병 3행)은 제외했다. 역병은 판단 대상이 아니라 **탄저병과 비교하는 원문**이다.

## 다시 만들기 (원본이 있는 PC)

```powershell
py -3 -m uv run --directory backend python -m app.knowledge.official_passages extract-ncpms <원본폴더>\ncpms-pepper-anthracnose-detail.json --license "사용자 확인(2026-11-22): 대회 시연 용도 이용 · NCPMS 이용약관 원문은 미대조" --out data\official\ncpms-pepper-anthracnose.json
py -3 -m uv run --directory backend python -m app.knowledge.official_passages extract-d4 "<원본폴더>\농림수산식품교육문화정보원_병해충 정보_20230911.csv" --topic 탄저병 --out data\official\d4-pepper-anthracnose.json
py -3 -m uv run --directory backend python -m app.knowledge.official_passages extract-d4 "<원본폴더>\농림수산식품교육문화정보원_병해충 정보_20230911.csv" --topic 역병 --out data\official\d4-pepper-phytophthora-blight.json
```

같은 결과인지 확인: `$env:FIELDS_CLUE_DATA_DIR="<원본폴더>"; py -3 -m uv run --project backend pytest backend/tests/test_official_data.py`

## Render Shell 적재 (`backend` 디렉터리)

```bash
uv run --no-sync alembic upgrade head
uv run --no-sync python -m app.knowledge.official_passages load data/official/ncpms-pepper-anthracnose.json
uv run --no-sync python -m app.knowledge.official_passages load data/official/d4-pepper-anthracnose.json
uv run --no-sync python -m app.knowledge.official_passages load data/official/d4-pepper-phytophthora-blight.json
uv run --no-sync python -m app.knowledge.official_passages load data/official/ncpms-pepper-phytophthora-blight.json
uv run --no-sync python -m app.knowledge.official_passages list
```

`list`에서 예전 점검표에서 옮긴 2문단 출처(`NCPMS-D00000195-…`, 문단 2개)를 찾아 숨긴다. 삭제하지 않는다.

```bash
uv run --no-sync python -m app.knowledge.official_passages retire <예전 출처 ID> --reason "NCPMS 원본 12문단으로 대체"
```

## 감별 관계 초안

`relations-pepper-anthracnose.csv`(20개, 모두 위 문단 ID 인용)는 [관계 검토 절차](../../../docs/relation-review.md)에 따라
`relation_drafts load` → `show` → 사용자 `review`로 적용한다. 적재만으로는 판단에 쓰이지 않는다.


## NCPMS 고추 병 전체 (`ncpms-pepper/`, 2026-12-03 수집)

- `ncpms-pepper/ncpms-catalog-pepper.json`: 고추 병 25개 목록(`scopes.py`가 읽어 분석 범위로 등록). `ncpms-pepper-D*.json`: 병 22개 원문.
- 탄저병(D00000195)·역병(D00000198) 파일은 위 표의 기존 원문과 겹쳐 지웠다(기존 관계표가 그 문단을 인용). TSWV(D00004471)는 응답에 설명이 없어 원문 파일이 없다.
- 바이러스 묶음은 `backend/data/knowledge/disease-groups.json`(사람 검토 대상).
- 관계표 초안: `relations-pepper-ncpms.csv`([검토 절차](../../../docs/relation-review.md)).

Render Shell 적재 순서(`backend`):

```bash
uv run --no-sync alembic upgrade head
uv run --no-sync python -m app.knowledge.official_passages load-dir data/official/ncpms-pepper
uv run --no-sync python -m app.knowledge.relation_drafts load data/official/relations-pepper-ncpms.csv
uv run --no-sync python -m app.knowledge.relation_drafts show --status draft --topic 흰가루병
```

## NCPMS 고추 병 전체 받기 (사용자 PC, DB 변경 없음)

[0006](../../../docs/decisions/0006-all-pepper-diseases.md). 저장소 루트 `.env`에 `NCPMS_OPENAPI_KEY`가 있는 PC에서, 저장소 루트에서 실행한다(`--directory backend`라서 `--out-dir`은 backend 기준).
병 검색(SVC01)으로 고추 병 목록을 받고, 병마다 상세(SVC05)의 증상·발생생태·방제방법만 파일로 만든다.
화학적 방제 칸은 옮기지 않는다. 이미 있는 파일은 덮어쓰지 않으므로 실패한 병만 다시 받으려면 그대로 다시 실행한다.

```powershell
py -3 -m uv run --directory backend python -m app.knowledge.official_passages fetch-ncpms-crop --crop 고추 --out-dir data\official\ncpms-pepper
```

결과: `ncpms-catalog-pepper.json`(병 목록·상태·상세 필드 이름) + `ncpms-pepper-<sickKey>.json`(병별 원문).
키는 파일·출력에 남지 않는다. 요청이 실패하면 `ncpms-check`로 요청 방식별 응답을 확인한다
(2026-12-02: `Accept: application/json` 헤더를 붙이면 NCPMS가 404를 돌려줘서 헤더를 뺐다).
목록 파일을 `backend/data/official/`에 두면 그 병들이 분석 범위가 되고, 폴더째 적재한다:

```bash
uv run --no-sync python -m app.knowledge.official_passages load-dir data/official/ncpms-pepper
```

## NCPMS에서 다른 병 원문 받기 (Render Shell, DB 변경 없음)

`scopes.py`에 등록된 작물·병만 받는다. 먼저 sickKey 후보를 검색하고, 맞는 키로 상세를 파일로 만든다.

```bash
uv run --no-sync python -m app.knowledge.official_passages fetch-ncpms --crop 고추 --topic 역병
uv run --no-sync python -m app.knowledge.official_passages fetch-ncpms --crop 고추 --topic 역병 --sick-key <위 결과의 sickKey> --out /tmp/ncpms-pepper-blight.json
cat /tmp/ncpms-pepper-blight.json
```

응답의 작물·병명이 다르면 파일을 만들지 않는다. 파일 내용을 공유하면 저장소의 적재 파일·관계표에 추가한다.

Render에서 NCPMS HTTPS 호출은 실패했다(2026-11-23). 키를 HTTP로 보내지 않으므로, 웹 상세 화면의 공개 원문을 복사해 적재 파일을 만든다.
