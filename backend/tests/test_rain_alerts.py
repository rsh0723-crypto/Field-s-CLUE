from datetime import datetime, timedelta

from sqlalchemy import func, select
from test_checklists import farm, sources
from test_records import connect

from app import checklists
from app.database import database_engine
from app.weather import collect
from app.weather.alert_policy import DEFAULT_POLICY, rain_groups
from app.weather.models import alerts, forecast_releases


def moment(value):
    return datetime.fromisoformat(value + "+09:00")


def fake_response(issued, rainy_hours):
    payload = sources()["forecast"]
    rows = payload["response"]["body"]["items"]["item"]
    for row in rows:
        row["baseDate"] = issued.strftime("%Y%m%d")
        row["baseTime"] = issued.strftime("%H%M")
        if row["category"] == "PTY" and row["fcstTime"] in rainy_hours:
            row["fcstValue"] = "1"
    return payload


def registered_farm(client, monkeypatch):
    monkeypatch.setattr(checklists, "utc_now", lambda: moment("2026-11-08T09:10:00"))
    farm_id = farm(client)
    assert client.post(f"/farms/{farm_id}/checklists/import", json=sources()).status_code == 200
    return farm_id


def test_three_releases_one_event_and_single_update(app_url, monkeypatch):
    calls = []

    def fetch(key, nx, ny, issued):
        assert key == "synthetic" and (nx, ny) == (91, 107)
        calls.append(issued)
        hours = {"0900", "1200", "1500"} if issued.hour == 17 else {"0900", "1200"}
        return fake_response(issued, hours)

    monkeypatch.setattr(collect, "fetch_forecast", fetch)
    engine = database_engine(app_url)
    with connect(app_url) as client:
        farm_id = registered_farm(client, monkeypatch)
        other = farm(client, "Synthetic second farm")
        endpoint = f"/farms/{farm_id}/alerts"
        for hour in (9, 12, 15):
            collect.collect_for_farm(
                engine, farm_id, "synthetic", moment(f"2026-11-08T{hour:02}:15:00")
            )
        inbox = {item["type"]: item for item in client.get(endpoint).json()}
        assert set(inbox) == {"regional", "event"}
        assert all(not item["official_prediction"] for item in inbox.values())
        assert inbox["regional"]["payload"]["days"] == [
            {"date_kst": "2026-11-09", "forecast_points": 3, "rain_points": 2},
        ]
        event = inbox["event"]
        assert event["version"] == 1
        response_path = f"/alerts/{event['id']}/response"
        assert (
            client.patch(f"/farms/{other}{response_path}", json={"response": "needed"}).status_code
            == 404
        )
        assert (
            client.patch(
                f"/farms/{farm_id}{response_path}", json={"response": "needed"}
            ).status_code
            == 200
        )

        change_time = moment("2026-11-08T18:15:00")
        release_id = collect.collect_for_farm(engine, farm_id, "synthetic", change_time)
        assert collect.collect_for_farm(engine, farm_id, "", change_time) == release_id
        updated = {item["type"]: item for item in client.get(endpoint).json()}
        assert updated["regional"] == inbox["regional"]
        assert (updated["event"]["id"], updated["event"]["version"]) == (event["id"], 2)
        assert len(updated["event"]["payload"]["rain_times"]) == 3
        assert updated["event"]["response"] == "needed"
        assert client.get(f"/farms/{other}/alerts").json() == []
    with engine.connect() as connection:
        assert connection.scalar(select(func.count()).select_from(forecast_releases)) == 4
        assert connection.scalar(select(func.count()).select_from(alerts)) == 2
    engine.dispose()
    assert len(calls) == 4


def test_quiet_hours_defer_both_alert_types(app_url, monkeypatch):
    monkeypatch.setattr(
        collect, "fetch_forecast", lambda key, nx, ny, issued: fake_response(issued, {"0900"})
    )
    engine = database_engine(app_url)
    with connect(app_url) as client:
        farm_id = registered_farm(client, monkeypatch)
        endpoint = f"/farms/{farm_id}/alerts"
        collect.collect_for_farm(engine, farm_id, "synthetic", moment("2026-11-08T21:00:00"))
        collect.collect_for_farm(engine, farm_id, "synthetic", moment("2026-11-09T05:59:00"))
        assert client.get(endpoint).json() == []
        collect.collect_for_farm(engine, farm_id, "synthetic", moment("2026-11-09T06:00:00"))
        inbox = client.get(endpoint).json()
        assert sorted(item["type"] for item in inbox) == ["event", "regional"]
        assert all(
            datetime.fromisoformat(item["delivered_at"].replace("Z", "+00:00"))
            == moment("2026-11-09T06:00:00")
            for item in inbox
        )
    engine.dispose()


def test_rain_gap_at_boundary_and_quiet_hour_boundaries():
    first = moment("2026-11-08T09:00:00")
    second = first + timedelta(hours=6)
    third = second + timedelta(hours=6, minutes=1)
    assert rain_groups([third, second, first], DEFAULT_POLICY.rain_gap) == [
        [first, second],
        [third],
    ]
    assert DEFAULT_POLICY.available_at(moment("2026-11-08T20:59:00")) == moment(
        "2026-11-08T20:59:00"
    )
    assert DEFAULT_POLICY.available_at(moment("2026-11-08T21:00:00")) == moment(
        "2026-11-09T06:00:00"
    )
