# 감별 관계 검토 · 고추 탄저병과 역병(비교)

2026-11-23 사용자 결정(A1·A2): 분석 대상은 **고추 탄저병**, 첫 비교 대상은 **고추 역병**, 관계 검토자는 **사용자 본인**.
검토는 "관계가 인용한 공식 원문 문단이 정말 그렇게 말하는가"를 대조하는 운영자 검토다. 전문가 감수가 아니므로
검토자 표시는 실명 대신 `운영자(원문 대조)`를 권한다(화면에 그대로 보인다).

## 고추 병 전체 초안 (2026-12-03, 0006)

[`backend/data/official/relations-pepper-ncpms.csv`](../backend/data/official/relations-pepper-ncpms.csv) — 199개, NCPMS 고추 병 22개(탄저병·역병은 아래 기존 표).
모두 `ncpms-pepper/` 원문 문단을 인용하는 Claude 초안이며 검토 전이다. 열 `note`에 인용 문단 앞부분을 적어 두었다.

| 관계 | 개수 | 읽는 법 |
| --- | --- | --- |
| applies_to | 46 | 고추·부위(잎·과실·줄기·뿌리·지제부·어린 모) |
| has_clue | 53 | 눈에 보이는 단서. 여러 병이 같은 단서를 가지면 같은 ID(예: 잎 모자이크, 잎 갈색 작은 점무늬, 과실 움푹한 원형 반점) |
| risk_condition | 44 | 원문이 말하는 발생 조건(수치 기준 아님) |
| treated_by | 56 | 일반 관리. 등록약제 살포 문단은 관계로 만들지 않고 등록 정보로 안내. `ACT_APHID_CONTROL`(진딧물 방제)은 살충제 관련이라 검토 후 pesticide로 분류 |

- 같은 단서 ID를 여러 병이 쓰므로, 검토 후 '움푹한 원형 반점'만으로는 탄저병·검은곰팡이병 사이에서 보류하고 구분 단서(겹무늬, 검은 곰팡이)를 묻는다.
- 바이러스 묶음(`backend/data/knowledge/disease-groups.json`)도 함께 본다: 누른모자이크병·모자이크병·옆맥투명병·위조병·원형반점병.
  병마다 NCPMS 원문에서 '바이러스'라고 적힌 문단(`passage_id`)과 그 문장(`quote`)을 적는다. 근거 문단이 없는 병은 넣지 않는다.

  | 병 | 근거 문단 | 원문 |
  | --- | --- | --- |
  | 누른모자이크병 | `NCPMS-D00000188-ded0ed98b267-P007` | "…이 바이러스에 의한 병 발생이 확인되었다." |
  | 모자이크병 | `NCPMS-D00000189-298fc93e8f2e-P001` | "4종류의 바이러스에 의해서 발생한다." |
  | 옆맥투명병 | `NCPMS-D00004094-34b8c136ff84-P007` | "…이 바이러스에 의한 병발생이 확인되었다." |
  | 위조병 | `NCPMS-D00004097-80a4659fc5bf-P007` | "…이 바이러스에 의한 병 발생이 확인되었다." |
  | 원형반점병 | `NCPMS-D00004098-fef8bda2575a-P001` | "토마토반점위조바이러스에 감염된 작물체는…" |

  누른모자이크병·옆맥투명병·위조병은 원문 증상 문장이 같다(BBWV). 토마토반점위조바이러스(TSWV, D00004471)는 NCPMS에 설명 문단이 없어
  묶음에서 뺐다(사용자 결정 2026-12-03). TSWV는 다른 병처럼 따로 판정되며, 검토된 관계가 없으므로 판정에 나오지 않는다.
  시험(`test_every_group_member_cites_a_passage_that_says_virus`)이 근거 문단이 저장소 원문에 있고 '바이러스'를 담는지 확인한다.
- 병 단위로 읽고 검토한다(`show --status draft --topic 흰가루병` → `review --topic 흰가루병`). 판정에 쓰이는 has_clue·applies_to를 먼저 본다.
- 조치 분류 일괄(검토 뒤, 몇 번이든 다시 실행 가능): `uv run --no-sync python -m app.knowledge.classify_action --reviewed-in data/official/relations-pepper-ncpms.csv --pesticide ACT_APHID_CONTROL`.
  검토된 조치만 분류하고(진딧물 방제는 등록 살충제 안내라 pesticide, 나머지 general), 아직 검토 안 된 조치는 `not_reviewed`로 알려 준다.

## 초안 (탄저병·역병, 2026-11-23)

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
