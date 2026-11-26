"""Daily all-farms weather comparison: who is checked, no duplicates, token-only endpoint.

Fake forecasts only; no network.
"""

from datetime import UTC, datetime

from fastapi.testclient import TestClient
from sqlalchemy import func, insert, select
from test_demo_access import settings
from test_symptoms import prepare
from test_weather_pattern import JULY, Fake

from app.cases.models import case_weather_snapshots, cases
from app.farm_location import farm_locations
from app.main import create_app
from app.models import Farm
from app.weather.models import alerts, farm_settings
from app.weather.pattern import check_all

NOW = datetime(2026, 7, 26, 3, tzinfo=UTC)  # 12:00 KST, outside quiet hours
RECORDED = datetime(2025, 7, 28, 3, tzinfo=UTC)
SIMILAR = {**JULY, "rain_hours": 15, "mean_temp": 25.0, "mean_humidity": 85}


def add_farm(engine, name, *, alerts_on, grid=(91, 106), recorded=True):
    with engine.begin() as connection:
        farm_id = connection.execute(insert(Farm).values(
            name=name, crop="고추", repeat_cropping=False).returning(Farm.id)).scalar_one()
        farm_id = str(farm_id)
        connection.execute(insert(farm_locations).values(
            farm_id=farm_id, latitude=36.5, longitude=128.7,
            grid_nx=grid[0], grid_ny=grid[1], version=1))
        if recorded:
            connection.execute(insert(cases).values(
                id=f"case-{name}", farm_id=farm_id, season="2025 증상 점검",
                opened_at=RECORDED, status="open"))
            connection.execute(insert(case_weather_snapshots).values(
                id=f"snap-{name}", case_id=f"case-{name}", captured_at=RECORDED,
                payload={"pattern": JULY, "suspected": "탄저병", "official_prediction": False}))
        connection.execute(insert(farm_settings).values(
            farm_id=farm_id, own_record_alerts=alerts_on))
    return farm_id


def test_daily_job_checks_farms_with_alerts_on_once_a_day(app_url):
    engine = prepare(app_url)
    a = add_farm(engine, "a", alerts_on=True)
    b = add_farm(engine, "b", alerts_on=True)            # same 5 km grid as a
    c = add_farm(engine, "c", alerts_on=True, grid=(60, 127))
    add_farm(engine, "off", alerts_on=False)              # alerts off: not checked
    add_farm(engine, "empty", alerts_on=True, recorded=False)  # no weather-kept record
    source = Fake(SIMILAR)
    first = check_all(engine, source, NOW)
    assert first["farms"] == 3 and first["matched_farms"] == 3 and first["delivered"] == 3
    assert first["forecast_grids"] == 2 and sorted(source.calls) == [(60, 127), (91, 106)]
    again = check_all(engine, Fake(SIMILAR), NOW)
    assert again["farms"] == 3 and again["failed"] == 0
    with engine.connect() as connection:
        rows = connection.execute(select(alerts.c.farm_id, func.count())
                                  .where(alerts.c.basis == "own_record")
                                  .group_by(alerts.c.farm_id)).all()
    assert {str(r[0]): r[1] for r in rows} == {a: 1, b: 1, c: 1}  # same day: no duplicates
    quiet = check_all(engine, Fake({**JULY, "rain_hours": 0}), NOW)
    assert quiet["matched_farms"] == 0 and quiet["by_status"] == {"no_match": 3}


def test_job_endpoint_is_off_without_a_token_and_needs_the_right_one(app_url):
    engine = prepare(app_url)
    add_farm(engine, "a", alerts_on=True)
    with TestClient(create_app(settings(app_url))) as client:
        assert client.post("/jobs/weather-pattern").status_code == 404
    app = create_app(settings(app_url, pattern_job_token="job-token-for-tests",
                              pattern_min_gap_days=0))
    with TestClient(app) as client:
        client.app.state.weather_pattern = Fake(SIMILAR)
        assert client.post("/jobs/weather-pattern").status_code == 401
        assert client.post("/jobs/weather-pattern",
                           headers={"X-Job-Token": "wrong"}).status_code == 401
        ok = client.post("/jobs/weather-pattern", headers={"X-Job-Token": "job-token-for-tests"})
        assert ok.status_code == 200 and ok.json()["farms"] == 1
        # The token does not open anything else.
        other = client.get("/farms", headers={"X-Job-Token": "job-token-for-tests"})
        assert other.status_code == 401
