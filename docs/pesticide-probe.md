# D5 농약 등록 확인 명령 (C2)

원칙: [0003](decisions/0003-facts-judgment-explanation.md). 약제는 공식 등록 정보를 **표 그대로** 보이고 제품 라벨 확인을 안내한다.
이 명령은 앱 표시(C5) 전에 실제 응답 필드를 사람이 확인하기 위한 **1회 조회**다. DB를 바꾸지 않고, 결과를 파일로만 남긴다.

## 대상 API

농촌진흥청 농약안전정보시스템 OpenAPI 이용안내(<https://psis.rda.go.kr/psis/cont/contentMain.ps?menuId=PS00381>) 기준.
개발 컨테이너에서는 기관 사이트 접근이 막혀 안내 페이지 원문을 직접 확인하지 못했다(2026-11-23). 아래는 검색 결과 요약으로 확인한 범위다.

| 항목 | 내용 | 확인 |
| --- | --- | --- |
| 요청 주소 | 안내서 표기 `http://psis.rda.go.kr/openApi/service.do` | 명령은 **HTTPS만** 사용(키를 HTTP로 보내지 않음) |
| serviceCode | `SVC01` 목록, `SVC02` 상세 | 명령은 SVC01만 |
| serviceType | XML·Ajax 중 선택 | 코드값 미확인 → 기본 `AA001`, `--service-type`으로 변경 |
| displayCount / startPoint | 기본 10, 최대 50 / 시작 위치 | 50, 1 |
| 응답 필드 | cropName, diseaseWeedName, useName, pestiKorName, pestiBrandName, compName, engName, pestiCode, diseaseUseSeq | 실제 응답으로 확인 필요 |
| 검색 변수 | 작물·병해충으로 거르는 요청 변수 이름 | **미확인**. `cropName`·`diseaseWeedName`을 보내고, 결과 파일에서 일치 행을 따로 센다 |

## 실행 (Render Shell, `backend`)

Render Environment에 `Pesticide_Registration_OPENAPI_KEY`가 있어야 한다(값은 출력·기록하지 않음).

```bash
uv run --no-sync python -m app.pesticide_probe --out /tmp/psis-probe.json
```

```bash
cat /tmp/psis-probe.json | head -80
```

화면 출력은 요약 한 줄(`status`, `http_status`, `format`, `item_count`, `matching_crop_and_disease`, `guide_fields_missing`)이다.
파일에는 조회 시각, 요청 변수(키 제외), 응답 형식·필드 목록, 고추+탄저병 일치 행 최대 50개, 목록이 아니면 응답 앞부분 1,500자가 들어간다. 응답 안에 키가 있으면 `[apiKey]`로 바꾼다.

- HTTPS 실패·거절: 실패 문구만 출력하고 멈춘다. HTTP 전환·인증서 검증 끄기는 하지 않는다.
- 응답 형식이 다르면: `--service-type <코드>` 또는 `--param 이름=값`으로 다시 1회.
- 브라우저로 받은 응답 파일이 있으면 네트워크 없이 분석: `--file 받은파일.xml --out /tmp/psis-probe.json`

## U5 공유 범위

`/tmp/psis-probe.json`의 `http_status`, `format`, `item_count`, `fields`, `guide_fields_missing`, `matching_crop_and_disease`,
`header`, 그리고 `sample_items` 1~2행. 키·요청 URL은 파일에 없다.

## 다음 (C5)

U5에서 필드와 고추·탄저병 일치가 확인될 때만 앱에 표로 보인다(조회 시각, 라벨 확인 안내, LLM 미경유).
확인되지 않으면 지금처럼 농약안전정보시스템 링크만 둔다.

## U5 결과 (2026-11-23, 사용자 Render Shell)

- HTTPS 200, `text/xml`, `serviceType=AA001` 동작. `cropName`·`diseaseWeedName` 요청 변수로 실제 검색됨
  (고추+탄저병 `totalCount` 628, 첫 50건 모두 일치).
- 응답 필드: applyFirstRegDate, cmpaItmNm, compName, cropCd, cropLrclCd, cropLrclNm, cropName, dilutUnit,
  diseaseUseSeq, diseaseWeedName, engName, indictSymbl, pestiBrandName, pestiCode, pestiKorName, pestiUse,
  useName, useNum, useSuittime, wafindex. 안내서 필드 누락 없음.

# D5 등록 정보 표시 (C5)

## 적재 (Render Shell, `backend`) — 사람이 실행

```bash
uv run --no-sync alembic upgrade head   # 기대: 0017_pesticide_registry (head)
uv run --no-sync python -m app.pesticide_registry load --crop 고추 --disease 탄저병
uv run --no-sync python -m app.pesticide_registry load --crop 고추 --disease 역병
uv run --no-sync python -m app.pesticide_registry list
```

고추 병 전체(0006): `uv run --no-sync python -m app.pesticide_registry load --crop 고추 --all`. 병마다 따로 저장하고 실패한 병만 출력에 표시한다(종료 코드 1).

(2026-12-05) 병 이름 맞추기:
- 등록 정보는 앱이 실시간으로 조회하지 않는다. 위 명령으로 받아 둔 병만 결과 화면에 표가 나오고, 받지 않은 병은 '아직 조회해 둔 등록 정보가 없어요'가 보인다. 어떤 병을 받아 두었는지는 `list`로 확인한다.
- 병해충 이름 칸에 **그 병 이름 자체**가 있는 행만 둔다. 더 긴 다른 병 이름 속의 글자는 세지 않는다(점무늬병에 세균점무늬병·갈색점무늬병, 모자이크병에 누른모자이크병 행이 섞이지 않게).
- 목록 이름이 둘인 병('점무늬병, 흰별무늬병')은 이름마다 조회해 합치고, 괄호 속 설명은 빼고 조회한다('토마토반점위조바이러스(TSWV)').
- 끝까지 받은 응답에 그 병 이름의 행이 없으면 '등록된 약제 없음'을 조회 시각과 함께 저장해(`"status": "none_registered"`) 화면에 '○시 조회 기준 등록된 약제가 없어요'로 보인다.
  - 응답에 다른 이름의 행만 있었으면(`total_count` > 0) 이전 표를 대신한다. 2026-12-05 운영의 점무늬병 표 217건은 세균점무늬병 120건 + 갈색점무늬병 97건이 이름 일부 일치로 들어간 것이어서 이렇게 바로잡는다.
  - 응답이 0건(`total_count` 0)인데 이전에 받은 행이 있으면 덮어쓰지 않는다(빈 응답 오류 대비).
  - 등록 약제가 없을 때 화면은 고정 문구로 할 일을 보인다(2026-12-05 사용자 요청, 제품 이름은 고르지 않음): 다른 병·다른 작물에 등록된 약을 대신 쓰지 않기(등록되지 않은 약은 잔류농약 기준 PLS를 넘을 수 있음), 결과의 관리 방법(공식 원문) 먼저, 번지거나 판단이 어려우면 농업기술센터 문의, 최신 등록 정보 확인 링크.

2026-12-05 운영 적재 결과(`load --crop 고추 --all`, 25개 병):
- 받음 8: 탄저병 632, 역병 317, 흰가루병 150, 잿빛곰팡이병 139, 세균점무늬병 120, 갈색점무늬병 97, 풋마름병 15, 잘록병 13.
- 등록 없음, 응답 0건 15: 검은곰팡이병, 누른모자이크병, 모자이크병, 옆맥투명병, TSWV, 무름병, 검은점열매썩음병, 흰무늬병, 궤양병, 겹무늬병, 꼭지썩음병, 균핵병, 위조병, 원형반점병, 시들음병.
  조회는 이름 일부로도 찾으므로(점무늬병으로 세균점무늬병이 나옴) 0건이면 그 이름이 들어간 고추 등록이 없다는 뜻이다. 바이러스병은 매개충(진딧물·총채벌레) 표를 보인다.
- 다른 이름 행만 옴 2: 점무늬병, '점무늬병, 흰별무늬병'(217건 모두 세균점무늬병·갈색점무늬병) → 등록 없음으로 바로잡음.

바이러스를 옮기는 해충(2026-12-03): `uv run --no-sync python -m app.pesticide_registry load --crop 고추 --vectors`.
`backend/data/knowledge/disease-vectors.json`의 해충(진딧물·총채벌레)마다 원문에 나온 이름(진딧물·복숭아혹진딧물·목화진딧물 / 총채벌레·꽃노랑총채벌레)으로 조회해
병해충 이름에 해충 이름이 들어간 행만 합쳐 저장한다. 한 이름이라도 응답이 불완전하면 그 해충은 저장하지 않는다.
해충은 판정하지 않고, 바이러스병 의심 결과의 '등록 약제' 아래에 원문 문장과 함께 보인다.

- 전체 페이지(50건씩)를 받은 뒤에만 저장한다. 일부만 받았거나 일치 행이 0건이면 저장하지 않는다.
- 작물명에 `고추`, 병해충명에 해당 병이 들어간 행만, 아래 필드만 저장(`pesticide_registry_snapshots`, 조회 시각 포함).
  같은 명령을 다시 실행하면 새 스냅샷이 추가되고 앱은 가장 최근 것을 보인다.
- `scopes.py`에 없는 작물·병해충은 적재하지 않는다.

## 앱 표시

- `GET /farms/{id}/pesticide-registrations?disease=탄저병` → 최근 스냅샷 그대로(조회 시각·전체 건수·출처·라벨 안내).
- Clue ‘질문하기’의 약제 질문(고정 답 아래)과 ‘증상 확인’ 결과(후보별)에 **등록 약제 정보 보기**(눌러서 열기).
  이름 검색·20건씩 더 보기만 있고, 정렬·추천·선택은 없다. LLM 요청에 이 표를 넣지 않는다.

| 화면 이름 | 필드 | 비고 |
| --- | --- | --- |
| 상표명 | pestiBrandName | |
| 품목명 | pestiKorName | |
| 회사 | compName | |
| 용도 | useName | |
| 작물 / 병해충 | cropName / diseaseWeedName | |
| 사용 적기·방법 | pestiUse | 예: "발병 초부터 경엽처리" |
| 희석배수 | dilutUnit | 예: "1000배 -" |
| 안전사용기준(수확 ~일 전) | useSuittime | 안내서 정의 확인(2026-11-23 사용자) |
| 안전사용기준(~회 이내) | useNum | 안내서 정의 확인(2026-11-23 사용자) |
| 계통 표시 | indictSymbl | 예: "라3+나1" |

저장만 하고 보이지 않는 필드: pestiCode, diseaseUseSeq, engName, applyFirstRegDate. cmpaItmNm·cropCd·wafindex 등은 저장하지 않는다.

## 운영 적재 결과 (2026-11-23, 사용자 Render Shell)

| 작물 | 병해충 | 전체 | 저장 | 제외 | 조회 시각(UTC) |
| --- | --- | --- | --- | --- | --- |
| 고추 | 탄저병 | 628 | 628 | 0 | 2026-11-23 02:21 |
| 고추 | 역병 | 312 | 312 | 0 | 2026-11-23 02:22 |
