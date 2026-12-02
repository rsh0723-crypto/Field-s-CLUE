# 비슷한 날씨 알림 자동 실행 (매일)

증상 기록을 저장할 때 남긴 3일 예보 패턴(비 시간·평균 기온·습도)을 **매일 아침 새 예보와 비교**해, 비슷하면 그 밭의 알림함에 넣는다. 그동안은 My Farm › 알림의 ‘지금 비교하기’를 눌러야만 비교했다.

- 대상: ‘우리 밭 기록 알림’을 켠 밭 중 날씨가 함께 저장된 증상 기록이 있는 밭(최대 500곳).
- 비교 기준: 기존과 같다(`weather-pattern-1`: 그때 비가 왔으면 비 시간 절반 이상, 기온 ±3℃, 습도 ±10%, `PATTERN_MIN_GAP_DAYS` 지난 기록만). 내 기록 기반 비교이며 공식 예측이 아니다.
- 지난 기록 리마인드(0006, 2026-12-02 사용자 결정): 알림에 그때 날짜(올해·작년·연도), 사람이 '있음'으로 확인한 단서(`signs`),
  그때 적은 기록 내용(`note`, 200자)을 함께 넣는다. 날짜만으로 알리지 않고 **비슷한 날씨가 예보될 때만** 다시 알려 준다.
  기록 내용은 그 밭의 알림함에만 보이며 모델로 보내지 않는다.
- 중복 없음: 알림은 ‘사례 + 날짜’로 한 번만 생긴다. 같은 날 여러 번 돌려도 늘지 않는다.
- 예보 호출: 같은 5 km 격자는 한 번만 부른다. 기상청 키가 없거나 호출이 실패하면 그 밭은 `no_forecast`로 넘어간다.
- 밭 하나가 실패해도 나머지는 계속한다. 결과는 `farms`·`matched_farms`·`delivered`·`failed`·`by_status`로 돌려준다.

## 실행 경로

| 경로 | 언제 | 무엇 |
| --- | --- | --- |
| GitHub Actions `Daily weather pattern alerts` | 매일 06:20 KST, 또는 Actions 탭에서 수동 실행 | `/health`로 Render를 깨운 뒤 `POST /jobs/weather-pattern`을 `X-Job-Token`과 함께 호출 |
| `POST /jobs/weather-pattern` | 위 작업이 호출 | `PATTERN_JOB_TOKEN`이 비어 있으면 404, 토큰이 틀리면 401. 이 토큰으로는 다른 API를 쓸 수 없다 |
| `uv run --no-sync python -m app.weather.pattern_job` | 운영자가 Render Shell 등에서 직접 | 같은 비교를 한 번 실행하고 결과 JSON을 출력 |

## 켜는 방법 (사람 작업, 한 번)

1. 임의의 긴 문자열을 하나 만든다(예: PowerShell `[guid]::NewGuid().ToString() + [guid]::NewGuid().ToString()`). 채팅·문서·커밋에 적지 않는다.
2. Render › field-s-clue › Environment에 `PATTERN_JOB_TOKEN` = 그 문자열 → Save(재배포).
3. GitHub 저장소 › Settings › Secrets and variables › Actions › New repository secret: `PATTERN_JOB_TOKEN` = 같은 문자열.
4. (선택) API 주소가 다르면 Variables에 `API_URL`.
5. Actions › Daily weather pattern alerts › Run workflow로 한 번 실행해 요약(`farms …, matched …, delivered …`)을 확인한다.

끄려면 Render의 `PATTERN_JOB_TOKEN`을 지우면 된다(엔드포인트가 404가 된다).

## 검증

- `backend/tests/test_weather_pattern_job.py`: 알림 켠 밭만 비교, 같은 격자 예보 1회, 같은 날 두 번 실행해도 알림 1개, 비슷하지 않으면 0개, 토큰 없음 404·틀림 401·맞음 200, 토큰으로 다른 API 접근 불가.
- 가짜 예보만 쓴다. 실제 기상청 호출은 운영에서 Actions 수동 실행으로 확인한다.
