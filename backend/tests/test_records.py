import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


@pytest.fixture
def app_url(tmp_path, monkeypatch):
    # PostgreSQL CI must point at a dedicated disposable database.
    url = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{tmp_path / 'test.sqlite3'}"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    command.upgrade(config, "head")
    command.upgrade(config, "head")  # repeat migrations are safe
    return url


def connect(url):
    return TestClient(create_app(Settings(_env_file=None, database_url=url)))


def test_persistence_isolation_status_and_validation(app_url):
    with connect(app_url) as client:
        farm = client.post(
            "/farms",
            json={
                "name": "합성 시험밭",
                "planted_on": "2026-04-01",
                "repeat_cropping": True,
            },
        ).json()
        other = client.post(
            "/farms",
            json={
                "name": "다른 합성밭",
                "planted_on": "2026-04-02",
            },
        ).json()
        path = f"/farms/{farm['id']}/records"
        response = client.post(
            path,
            json={
                "recorded_on": "2026-07-01",
                "kind": "watering",
                "notes": "합성 물주기 기록",
            },
        )
        assert response.status_code == 201
        item = response.json()
        assert item["status"] == "unknown"
        status_path = f"{path}/{item['id']}/status"
        changed = client.patch(status_path, json={"status": "later", "version": 1})
        assert changed.status_code == 200
        assert changed.json()["version"] == 2
        assert client.patch(status_path, json={"status": "done", "version": 1}).status_code == 409
        assert client.patch(status_path, json={"status": "done", "version": 2}).status_code == 200
        assert (
            client.patch(status_path, json={"status": "done", "version": 3}).json()["version"] == 3
        )
        history = client.get(f"{path}/{item['id']}/history").json()
        assert [entry["status"] for entry in history] == ["unknown", "later", "done"]
        wrong_farm = f"/farms/{other['id']}/records/{item['id']}"
        assert (
            client.patch(wrong_farm + "/status", json={"status": "later", "version": 3}).status_code
            == 404
        )
        assert client.get(wrong_farm + "/history").status_code == 404
        assert client.get(f"/farms/{other['id']}/records").json() == []
        assert (
            client.post(
                path,
                json={
                    "recorded_on": "bad-date",
                    "kind": "watering",
                    "notes": "test",
                },
            ).status_code
            == 422
        )
        assert (
            client.patch(status_path, json={"status": "invalid", "version": 3}).status_code == 422
        )
        assert (
            client.post("/farms", json={"name": "   ", "planted_on": "2026-04-01"}).status_code
            == 422
        )
        assert (
            client.post(
                "/farms", json={"name": "밭", "crop": "사과", "planted_on": "2026-04-01"}
            ).status_code
            == 422
        )
        assert client.get("/farms/00000000-0000-0000-0000-000000000000/records").status_code == 404
    # Recreate the application/connection pool: records must survive restart.
    with connect(app_url) as restarted:
        records = restarted.get(path).json()
        assert records[0]["id"] == item["id"]
        assert records[0]["status"] == "done"
