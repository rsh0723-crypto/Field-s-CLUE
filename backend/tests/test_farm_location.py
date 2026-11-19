import logging

import pytest
from sqlalchemy import select
from test_checklists import farm
from test_rain_alerts import fake_response, moment
from test_records import connect

from app.database import database_engine
from app.farm_location import farm_locations
from app.weather import collect
from app.weather.grid import REFERENCE_GRID, REFERENCE_LATITUDE, REFERENCE_LONGITUDE, kma_grid


def test_kma_published_projection_origin_and_grid_bounds():
    # Public mathematical anchor from the KMA report, unrelated to a farm.
    assert kma_grid(REFERENCE_LATITUDE, REFERENCE_LONGITUDE) == (43, 136)
    assert kma_grid(REFERENCE_LATITUDE + 0.06, REFERENCE_LONGITUDE) == (43, 137)
    with pytest.raises(ValueError):
        kma_grid(float("nan"), REFERENCE_LONGITUDE)
    with pytest.raises(ValueError):
        kma_grid(0, 0)


def test_location_stored_privately_and_versions_isolated(app_url, caplog):
    caplog.set_level(logging.INFO)
    latitude = REFERENCE_LATITUDE + 0.00123
    longitude = REFERENCE_LONGITUDE + 0.00456
    body = {"latitude": latitude, "longitude": longitude, "version": 0}
    with connect(app_url) as client:
        farm_id = farm(client)
        other = farm(client, "Synthetic second farm")
        endpoint = f"/farms/{farm_id}/location"
        assert client.get(endpoint).json() is None
        created = client.patch(endpoint, json=body)
        assert created.status_code == 200
        assert created.json() == {"grid_nx": 43, "grid_ny": 136, "version": 1}
        assert client.get(endpoint).json() == created.json()
        assert client.get(f"/farms/{other}/location").json() is None
        assert "latitude" not in client.get("/farms").text
        assert client.patch(endpoint, json=body).status_code == 409

        invalid = client.patch(endpoint, json=body | {"unexpected": longitude})
        assert invalid.status_code == 422
        assert invalid.json() == {"detail": "위치 입력을 확인하세요."}
        malformed = client.patch(
            endpoint,
            content=f'{{"latitude": {latitude},',
            headers={"Content-Type": "application/json"},
        )
        assert malformed.status_code == 422
        for output in (created.text, invalid.text, malformed.text, caplog.text):
            assert str(latitude) not in output and str(longitude) not in output

        engine = database_engine(app_url)
        with engine.connect() as connection:
            row = connection.execute(select(farm_locations)).one()
            assert (row.latitude, row.longitude) == (latitude, longitude)
        engine.dispose()
        updated = client.patch(
            endpoint,
            json=body
            | {
                "latitude": REFERENCE_LATITUDE + 0.06,
                "version": 1,
            },
        )
        assert updated.json() == {"grid_nx": 43, "grid_ny": 137, "version": 2}


def test_collector_uses_saved_grid_without_checklist(app_url, monkeypatch):
    def fetch(key, nx, ny, issued):
        assert (nx, ny) == REFERENCE_GRID
        response = fake_response(issued, {"0900"})
        for row in response["response"]["body"]["items"]["item"]:
            row["nx"], row["ny"] = nx, ny
        return response

    monkeypatch.setattr(collect, "fetch_forecast", fetch)
    with connect(app_url) as client:
        farm_id = farm(client)
        assert (
            client.patch(
                f"/farms/{farm_id}/location",
                json={
                    "latitude": REFERENCE_LATITUDE,
                    "longitude": REFERENCE_LONGITUDE,
                    "version": 0,
                },
            ).status_code
            == 200
        )
        engine = database_engine(app_url)
        collect.collect_for_farm(engine, farm_id, "synthetic", moment("2026-11-08T09:15:00"))
        engine.dispose()
        assert {item["type"] for item in client.get(f"/farms/{farm_id}/alerts").json()} == {
            "regional",
            "event",
        }
