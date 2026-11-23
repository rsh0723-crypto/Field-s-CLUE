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
