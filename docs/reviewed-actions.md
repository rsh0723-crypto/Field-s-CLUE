# 검토된 조치 표시

## 운영자 분류

개발 DB에 `0008_action_display_policies`까지 적용한다. 기존 검토 절차에서
`treated_by` 관계를 검토한 뒤 조치 엔터티의 현재 버전을 확인한다.
검토를 맡은 운영자가 해당 버전의 문구를 읽고 `general` 또는 `pesticide`로 분류한다.
예시는 합성 조치 ID다.

```bash
uv run --directory backend python -m app.knowledge.classify_action ACTION_SYN_1 1 general
```

`general`은 약제 이름, 사용량, 희석배수, 살포 시기·간격을 제공하지 않는 일반 조치다.
`pesticide` 분류와 미분류 상태에서는 조치 문구와 연결 출처를 공개하지 않는다.
가져오기로 조치 엔터티의 버전이 오르면 새 버전을 검토하고 다시 분류한다.

## 조회 계약

`app.knowledge.actions.get_reviewed_actions(connection, candidate_id)`는
검토 완료 관계와 유효한 HTTP(S) 출처가 연결된 일반 조치의 ID, 적용 작물 ID,
표시 문구와 출처 URL을 반환한다. 호출자는 적용 작물 범위를 확인해 표시한다.
응답에는 농촌진흥청의 농약 등록과 안전사용기준 확인 링크도 포함된다.
사용자는 등록 정보와 제품 라벨을 확인한다. [농약안전정보시스템](https://psis.rda.go.kr/psis/agc/res/agchmRegistStusLst.ps)

검증에는 합성 조치와 합성 출처를 사용한다.

```bash
uv run --project backend pytest backend/tests/test_reviewed_actions.py
```
