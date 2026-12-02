# 감별 관계 검토 · 고추 탄저병과 역병(비교)

2026-11-23 사용자 결정(A1·A2): 분석 대상은 **고추 탄저병**, 첫 비교 대상은 **고추 역병**, 관계 검토자는 **사용자 본인**.
검토는 "관계가 인용한 공식 원문 문단이 정말 그렇게 말하는가"를 대조하는 운영자 검토다. 전문가 감수가 아니므로
검토자 표시는 실명 대신 `운영자(원문 대조)`를 권한다(화면에 그대로 보인다).

## 초안

[`backend/data/official/relations-pepper-anthracnose.csv`](../backend/data/official/relations-pepper-anthracnose.csv) — 30개(탄저병 13·역병 17), 모두 공식 원문 문단 ID를 인용한다.

| 묶음 | 탄저병 | 역병(비교) |
| --- | --- | --- |
| 해당 작물·부위(applies_to) | 고추, 과실 (NCPMS 증상 1) | 고추, 줄기 (D4 14) |
| 증상 단서(has_clue, 지지) | 움푹한 원형 반점, 겹무늬, 포자덩어리 (NCPMS 증상 2·3) | 땅 가까운 줄기 회갈색 썩음, 포기 시듦 (D4 14) |
| 구분 질문(distinguished_by) | "과실에 약간 움푹 들어간 원형 반점이 있나요?" | "땅에 가까운 줄기가 짙은 회갈색으로 썩었나요?" |
| 위험 조건(risk_condition) | 병든 종자·부위 월동, 노지, 장마기 비·바람 (NCPMS 발생생태 1~3), 온난·다우 (D4 48) | 습한 밭·배수 불량, 이어짓기 (D4 14) |
| 일반 조치(treated_by) | 건전종자·건전묘, 종자 소독, 잘 안 걸리는 품종 (NCPMS 방제 1~3) | — |

원문에 없는 반대 근거(counter)·가중치(strength)·수치 기준은 넣지 않았다. "등록약제 살포"(NCPMS 방제 4)는 관계로 만들지 않고
농약 등록 정보 링크로만 안내한다.

## Render Shell 절차 (`backend`)

```bash
uv run --no-sync python -m app.knowledge.relation_drafts load data/official/relations-pepper-anthracnose.csv
uv run --no-sync python -m app.knowledge.relation_drafts show --status draft
```

`show`는 관계마다 `탄저병 —has_clue(support)→ …`와 **근거 문단 원문**을 나란히 보여 준다. 원문이 그 관계를 말하는지 하나씩 읽고,
맞는 것만 검토 완료로 바꾼다(여러 ID를 한 번에 적을 수 있다).

```bash
uv run --no-sync python -m app.knowledge.relation_drafts review R_ANT_CLUE_SUNKEN_SPOT R_ANT_CLUE_RINGS --reviewer "운영자(원문 대조)"
```

병이 많을 때(0006)는 병 단위로 읽고 검토한다. `review --topic`은 그 병의 **draft 관계 전부**를 바꾸므로, 바로 앞의 `show` 출력을 끝까지 읽은 뒤에만 쓴다.
틀린 관계가 있으면 먼저 `withdraw`하고 나서 `review --topic`을 실행한다.

```bash
uv run --no-sync python -m app.knowledge.relation_drafts show --status draft --topic 흰가루병
uv run --no-sync python -m app.knowledge.relation_drafts review --topic 흰가루병 --reviewer "운영자(원문 대조)"
```

틀린 관계는 검토하지 않고 두거나 `withdraw <ID>`로 판단에서 뺀다. 조치(treated_by)를 검토했다면 조치 문구를 일반 조치로 분류해야 화면에 나온다.

```bash
uv run --no-sync python -m app.knowledge.classify_action ACT_HEALTHY_SEED_SEEDLING 1 general
uv run --no-sync python -m app.knowledge.classify_action ACT_SEED_DISINFECTION 1 general
uv run --no-sync python -m app.knowledge.classify_action ACT_RESISTANT_VARIETY 1 general
```

## 규칙

- 적재는 모두 `draft`다. 같은 CSV를 다시 적재하면 바뀌지 않는다. 내용이 바뀐 관계는 **다시 draft**가 되고 검토 기록이 지워진다.
- 관계는 적재된 공식 원문 문단만 인용할 수 있다. 문단의 작물·병이 관계와 다르거나, 대체(retire)된 출처면 전체 적재를 취소한다.
- 검토된 관계만 규칙 엔진(후보·판단 보류·구분 질문)과 질문 답변의 "검토된 지식" 근거에 쓰인다. 화면에는 검토자 표시가 함께 보인다.
- 병명을 확정하지 않는다. 후보는 가능성과 판단 보류로만 보인다.

시험: `tests/test_relation_drafts.py`(커밋된 원문·관계 파일로 적재·검토·재적재·거부·규칙 엔진 연동).
