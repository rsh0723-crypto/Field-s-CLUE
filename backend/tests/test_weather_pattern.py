"""Weather pattern kept with a symptom record, and a reminder when a similar forecast returns.

Fake forecasts only; no network. Rules, no model.
"""

from datetime import UTC, datetime, timedelta

from sqlalchemy import insert, select
from sqlalchemy.orm import Session
from test_checklists import farm
from test_records import connect
from test_symptoms import SPOT, prepare

from app.cases.models import case_observations, case_weather_snapshots, cases
from app.farm_location import farm_locations
from app.knowledge.models import entities
from app.weather.models import alerts, farm_settings
from app.weather.pattern import PatternRules, check, compare, summarize
from app.weather.summary import KST

JULY = {"rain_hours": 20, "mean_temp": 26.0, "max_temp": 31.0, "mean_humidity": 88,
        "max_humidity": 98, "hours": 72, "from": "2025-07-28T00:00:00+00:00",
        "to": "2025-07-30T23:00:00+00:00", "source": "기상청 단기예보"}


class Fake:
    def __init__(self, pattern):
        self.pattern, self.calls = pattern, []

    def upcoming(self, grid, now):
        self.calls.append(grid)
        return self.pattern


def test_summary_counts_rain_hours_and_averages():
    start = datetime(2026, 7, 28, tzinfo=KST)
    points = {start + timedelta(hours=h): {"TMP": str(24 + h % 4), "REH": "90",
                                           "PTY": "1" if h < 5 else "0", "POP": "80", "PCP": "1"}
              for h in range(80)}
    summary = summarize(points, start)
    assert summary["hours"] == 72 and summary["rain_hours"] == 5
    assert summary["mean_humidity"] == 90 and 24 <= summary["mean_temp"] <= 27


def test_similarity_rules_need_rain_when_it_rained_then():
    near = {**JULY, "rain_hours": 12, "mean_temp": 27.5, "mean_humidity": 82}
    ok, reasons = compare(JULY, near)
    assert ok and reasons[0].startswith("비 예보 12시간 (그때 20시간)")
    assert not compare(JULY, {**near, "rain_hours": 3})[0]
    assert not compare(JULY, {**near, "mean_temp": 21.0})[0]
    assert not compare(JULY, {**near, "mean_humidity": 60})[0]
    dry = {**JULY, "rain_hours": 0}
    assert compare(dry, {**near, "rain_hours": 0})[0]


def test_save_keeps_the_pattern_and_suspected_name_and_explains_the_cause(app_url):
    engine = prepare(app_url)
    with connect(app_url) as client:
        fid = farm(client)
        body = {"text": "열매에 움푹한 반점",
                "observations": [{"clue_id": SPOT, "state": "support"}]}
        client.app.state.weather_pattern = Fake(JULY)
        no_place = client.post(f"/farms/{fid}/symptoms", json=body).json()
        assert no_place["saved"]["pattern"] is None and no_place["saved"]["has_location"] is False
        with engine.begin() as connection:
            connection.execute(insert(farm_locations).values(
                farm_id=fid, latitude=36.5, longitude=128.7, grid_nx=91, grid_ny=106, version=1))
        saved = client.post(f"/farms/{fid}/symptoms", json=body).json()
        listed = client.get(f"/farms/{fid}/symptoms/cases").json()["cases"]
    assert saved["saved"]["pattern"]["rain_hours"] == 20 and saved["saved"]["suspected"] == "탄저병"
    cause = saved["judgment"]["cause"]
    titles = [step["title"] for step in cause["steps"]]
    assert titles == ["균이 숨어 있어요", "비·바람에 퍼져요", "이럴 때 많이 생겨요"]
    assert "장마기" in cause["steps"][1]["sources"][0]["text"]
    assert "공식 예측 아님" in cause["weather_note"]
    assert listed[0]["suspected"] == "탄저병"
    assert listed[0]["signs"] == ["과실에 약간 움푹 들어간 원형 반점"]
    # Summary card data: absent signs, photo count, the passages behind the cause steps.
    assert listed[0]["absent"] == [] and listed[0]["photos"] == 0 and listed[0]["crop"]
    assert listed[0]["sources"] and all(" · " in locator for locator in listed[0]["sources"])
    assert listed[0]["pattern"]["mean_humidity"] == 88 and listed[1]["pattern"] is None


def test_similar_forecast_creates_a_reminder_only_when_own_record_alerts_are_on(app_url):
    engine = prepare(app_url)
    with connect(app_url) as client:
        fid = farm(client)
        assert client.post(f"/farms/{fid}/alerts/pattern-check").json()["status"] == "no_location"
    recorded = datetime(2025, 7, 28, 3, tzinfo=UTC)
    with engine.begin() as connection:
        connection.execute(insert(farm_locations).values(
            farm_id=fid, latitude=36.5, longitude=128.7, grid_nx=91, grid_ny=106, version=1))
        connection.execute(insert(cases).values(
            id="case-july", farm_id=fid, season="2025 증상 점검", opened_at=recorded,
            status="open"))
        connection.execute(insert(case_weather_snapshots).values(
            id="snap-july", case_id="case-july", captured_at=recorded,
            payload={"pattern": JULY, "suspected": "탄저병", "official_prediction": False}))
        connection.execute(insert(entities).values(
            id="CLUE_SYN_SPOT", kind="clue", label="합성 과실 반점", description="", version=1))
        connection.execute(insert(case_observations).values(
            id="obs-july", case_id="case-july", clue_id="CLUE_SYN_SPOT", state="support",
            source="farmer"))
    now = datetime(2026, 7, 26, 3, tzinfo=UTC)  # 12:00 KST, outside quiet hours
    similar = Fake({**JULY, "rain_hours": 15, "mean_temp": 25.0, "mean_humidity": 85})
    with Session(engine) as session, session.begin():
        off = check(session, fid, similar, now)
    assert off["status"] == "matched" and off["delivered"] == 0 and not off["alerts_enabled"]
    message = off["matches"][0]["message"]
    assert "작년 7월 28일 탄저병 의심 기록 때와 비슷한 날씨" in message
    assert "그때 본 단서: 합성 과실 반점" in message  # reminded of what was seen (0006)
    with engine.begin() as connection:
        connection.execute(insert(farm_settings).values(farm_id=fid, own_record_alerts=True))
    with Session(engine) as session, session.begin():
        on = check(session, fid, similar, now)
        again = check(session, fid, similar, now)
        different = check(session, fid, Fake({**JULY, "rain_hours": 0}), now + timedelta(days=1))
    assert on["delivered"] == 1 and again["matches"] and different["status"] == "no_match"
    with engine.connect() as connection:
        rows = connection.execute(select(alerts.c.basis, alerts.c.delivered_at, alerts.c.payload)
                                  .where(alerts.c.farm_id == fid)).all()
    assert len(rows) == 1 and rows[0].basis == "own_record"
    assert rows[0].payload["kind"] == "weather_pattern" and rows[0].payload["reasons"]
    assert rows[0].payload["signs"] == ["합성 과실 반점"]
    assert rows[0].payload["when"] == "작년 7월 28일"
    with Session(engine) as session, session.begin():
        too_soon = check(session, fid, similar, recorded + timedelta(hours=5), PatternRules())
    assert too_soon["status"] == "no_records"
