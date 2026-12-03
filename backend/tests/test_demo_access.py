import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import demo_access, geocoding
from app.config import Settings
from app.database import database_engine
from app.demo_access import AccessError, counters, sessions, take_limits
from app.main import create_app

ADMIN = "synthetic-admin-password-for-testing"
REVIEWER = "synthetic-reviewer-password-for-testing"
NOW = datetime(2026, 11, 21, 12, 0, tzinfo=UTC)


def settings(url, **overrides):
    values = dict(
        _env_file=None, database_url=url, demo_auth_enabled=True,
        demo_admin_password=ADMIN, demo_reviewer_password=REVIEWER,
    )
    return Settings(**(values | overrides))


def login(client, role="admin", password=None):
    response = client.post("/auth/login", json={
        "role": role, "password": password or (ADMIN if role == "admin" else REVIEWER),
    })
    assert response.status_code == 200, response.text
    return {"Authorization": "Bearer " + response.json()["access_token"]}


def seed(client, header):
    response = client.post("/farms", headers=header, json={
        "name": "합성 보호 데모 밭", "planted_on": "2026-04-01",
    })
    assert response.status_code == 201, response.text
    return response.json()["id"]


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    monkeypatch.setattr(demo_access, "utc_now", lambda: NOW)


def test_anonymous_api_docs_and_malformed_tokens_blocked_health_public(app_url):
    with TestClient(create_app(settings(app_url))) as client:
        assert client.get("/health").status_code == 200
        assert client.get("/auth/session").json()["role"] is None
        for path in ("/farms", "/docs", "/openapi.json", "/redoc"):
            assert client.get(path).status_code == 401
        assert client.post("/farms", json={}).status_code == 401
        for value in ("Basic anything", "Bearer short", "Bearer " + "x" * 43):
            response = client.get("/farms", headers={"Authorization": value})
            assert response.status_code == 401
            assert response.headers["Cache-Control"] == "no-store"
        token = login(client)["Authorization"][7:]
        assert client.get("/farms", params={"access_token": token}).status_code == 401


def test_sessions_hashed_persistent_logout_and_password_rotation(app_url, caplog):
    caplog.set_level(logging.INFO)
    with TestClient(create_app(settings(app_url))) as client:
        admin = login(client)
        reviewer = login(client, "reviewer")
        fid = seed(client, admin)
        assert client.get("/farms", headers=reviewer).json()[0]["id"] == fid
        engine = client.app.state.engine
        with engine.connect() as connection:
            stored = connection.execute(select(sessions)).all()
        token = admin["Authorization"][7:]
        assert len(stored) == 2
        assert token not in repr(stored) and ADMIN not in repr(stored)
        assert ADMIN not in caplog.text and token not in caplog.text
    with TestClient(create_app(settings(app_url))) as restarted:
        assert restarted.get("/farms", headers=admin).status_code == 200
        assert restarted.post("/auth/logout", headers=admin).status_code == 204
        assert restarted.get("/farms", headers=admin).status_code == 401
        admin = login(restarted)
    with TestClient(create_app(settings(
        app_url, demo_admin_password="synthetic-rotated-admin-password",
    ))) as rotated:
        assert rotated.get("/farms", headers=admin).status_code == 401
        assert rotated.get("/farms", headers=reviewer).status_code == 200


def test_expired_session_cannot_read_or_write(app_url, monkeypatch):
    with TestClient(create_app(settings(app_url, demo_session_minutes=5))) as client:
        header = login(client)
        monkeypatch.setattr(demo_access, "utc_now", lambda: NOW + timedelta(minutes=6))
        assert client.get("/auth/session", headers=header).json()["role"] is None
        assert client.get("/farms", headers=header).status_code == 401
        assert client.post("/farms", headers=header, json={}).status_code == 401


def test_reviewer_cannot_mutate_any_resource_or_call_external_services(app_url, monkeypatch):
    def unexpected(*args):
        pytest.fail("A read-only user must not call a provider")

    monkeypatch.setattr(geocoding, "lookup_address", unexpected)
    with TestClient(create_app(settings(app_url))) as client:
        admin, reviewer = login(client), login(client, "reviewer")
        fid = seed(client, admin)
        item = str(uuid4())
        base = f"/farms/{fid}"
        requests = [
            ("POST", "/farms"), ("POST", base + "/records"),
            ("PATCH", base + f"/records/{item}/status"),
            ("PATCH", base + "/location"), ("POST", base + "/location/address-search"),
            ("POST", base + "/location/address"), ("POST", base + "/checklists/import"),
            ("POST", base + "/checklists/refresh"), ("POST", base + "/soil/import"),
            ("POST", base + "/cases"), ("POST", base + f"/cases/{item}/photos"),
            ("DELETE", base + f"/cases/{item}/photos/{item}"),
            ("POST", base + f"/cases/{item}/assistant/preview"),
            ("POST", base + f"/cases/{item}/assistant/confirm"),
            ("PATCH", base + f"/alerts/{item}/response"),
        ]
        for method, path in requests:
            response = client.request(method, path, headers=reviewer, json={})
            assert response.status_code == 403, (method, path, response.text)
        for path in ("/farms", base + "/records", base + "/location", base + "/soil",
                     base + "/checklists/latest", base + "/alerts"):
            assert client.get(path, headers=reviewer).status_code == 200
        assert len(client.get("/farms", headers=admin).json()) == 1


def test_login_rate_and_private_validation(app_url):
    with TestClient(create_app(settings(app_url))) as client:
        for _ in range(20):
            response = client.post("/auth/login", json={"role": "admin", "password": "incorrect"})
            assert response.status_code == 401
            assert "incorrect" not in response.text
        denied = client.post("/auth/login", json={"role": "admin", "password": ADMIN})
        assert denied.status_code == 429
        assert int(denied.headers["Retry-After"]) >= 1
        invalid = client.post("/auth/login", json={"password": ADMIN, "unexpected": ADMIN})
        assert invalid.status_code == 422 and ADMIN not in invalid.text
        assert client.post("/auth/login", content="x" * 2049).status_code == 413


def test_render_defaults_to_auth_and_bad_config_fails_closed(app_url, monkeypatch):
    monkeypatch.setenv("RENDER", "true")
    monkeypatch.delenv("DEMO_AUTH_ENABLED", raising=False)
    automatic = Settings(_env_file=None, database_url=app_url)
    assert automatic.demo_auth_enabled
    assert Settings(_env_file=None, demo_auth_enabled=False).demo_auth_enabled
    with TestClient(create_app(automatic)) as client:
        assert client.get("/health").status_code == 200
        assert client.get("/farms").status_code == 503
        assert client.post(
            "/auth/login", json={"role": "admin", "password": "x"}
        ).status_code == 503
    for value in ("too-short", REVIEWER):
        with TestClient(create_app(settings(app_url, demo_admin_password=value))) as client:
            assert client.get("/farms").status_code == 503


@pytest.mark.parametrize("path,limit_name,first_status", [
    ("/location/address-search", "demo_geocode_daily_limit", 422),
    ("/checklists/refresh", "demo_forecast_daily_limit", 422),
    ("/cases/{case}/assistant/preview", "demo_ai_daily_limit", 404),
    ("/cases/{case}/assistant/preview", "demo_ai_minute_limit", 404),  # site-wide, per minute
])
def test_external_budgets_survive_new_sessions_and_restart(app_url, path, limit_name, first_status):
    config = settings(app_url, **{limit_name: 1})
    with TestClient(create_app(config)) as client:
        header = login(client)
        fid = seed(client, header)
        url = f"/farms/{fid}" + path.format(case=uuid4())
        # Invalid requests also reserve budget conservatively before reaching providers.
        first = client.post(url, headers=header, json={})
        assert first.status_code == first_status
        assert client.post(url, headers=header, json={}).status_code == 429
        header = login(client)
        assert client.post(url, headers=header, json={}).status_code == 429
    with TestClient(create_app(config)) as restarted:
        assert restarted.post(url, headers=header, json={}).status_code == 429


def test_budget_blocks_real_adapter_before_provider_and_zero_disables(app_url, monkeypatch):
    calls = []

    def lookup(*args):
        calls.append(1)
        return []

    monkeypatch.setattr(geocoding, "lookup_address", lookup)
    config = settings(app_url, kakao_rest_api_key="synthetic-key", demo_geocode_daily_limit=1)
    with TestClient(create_app(config)) as client:
        header = login(client)
        fid = seed(client, header)
        url = f"/farms/{fid}/location/address-search"
        body = {"query": "합성시 테스트로 101", "confirmed_external_lookup": True}
        assert client.post(url, headers=header, json=body).status_code == 200
        assert client.post(url, headers=header, json=body).status_code == 429
        assert calls == [1]
    with TestClient(create_app(settings(app_url, demo_geocode_daily_limit=0))) as disabled:
        assert disabled.post(url, headers=header, json=body).status_code == 429
        assert calls == [1]


def test_counters_atomic_under_concurrency_and_reset_at_kst_midnight(app_url):
    engine = database_engine(app_url)
    try:
        def attempt(_):
            try:
                take_limits(engine, [("synthetic", 86400, 3)], NOW)
                return True
            except AccessError:
                return False

        with ThreadPoolExecutor(max_workers=6) as executor:
            assert sum(executor.map(attempt, range(12))) == 3
        take_limits(engine, [("synthetic", 86400, 3)], NOW + timedelta(hours=4))
        with engine.connect() as connection:
            assert connection.scalar(select(counters.c.count).where(
                counters.c.scope == "synthetic"
            )) == 1
    finally:
        engine.dispose()


def test_authorization_cors_preflight_and_error_headers(app_url):
    with TestClient(create_app(settings(app_url))) as client:
        origin = "http://localhost:3000"
        response = client.options("/farms", headers={
            "Origin": origin, "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "Authorization,Content-Type",
        })
        assert response.status_code == 200
        denied = client.get("/farms", headers={"Origin": origin})
        assert denied.status_code == 401
        assert denied.headers["access-control-allow-origin"] == origin


def test_public_review_needs_no_password_but_is_always_read_only(app_url):
    public = settings(app_url, demo_public_review_enabled=True, demo_reviewer_password="")
    with TestClient(create_app(public)) as client:
        info = client.get("/auth/session").json()
        assert info["public_review_enabled"] and not info["reviewer_login_enabled"]
        response = client.post("/auth/review", json={"role": "admin", "password": ADMIN})
        assert response.status_code == 200
        assert response.json()["role"] == "reviewer"
        guest = {"Authorization": "Bearer " + response.json()["access_token"]}
        assert client.get("/farms", headers=guest).status_code == 200
        assert client.post("/farms", headers=guest, json={}).status_code == 403
        assert client.post("/auth/login", json={
            "role": "reviewer", "password": ADMIN,
        }).status_code == 401
    with TestClient(create_app(settings(app_url))) as private:
        assert private.post("/auth/review").status_code == 404
        assert private.get("/farms", headers=guest).status_code == 401


def test_public_review_rate_is_separate_and_fail_closed_without_admin_password(app_url):
    with TestClient(create_app(settings(app_url, demo_public_review_enabled=True))) as client:
        for _ in range(30):
            assert client.post("/auth/review").status_code == 200
        assert client.post("/auth/review").status_code == 429
        assert client.post(
            "/auth/login", json={"role": "admin", "password": ADMIN}
        ).status_code == 200
    with TestClient(create_app(settings(
        app_url, demo_public_review_enabled=True, demo_admin_password="",
    ))) as unconfigured:
        assert unconfigured.post("/auth/review").status_code == 503
        assert unconfigured.get("/farms").status_code == 503


def test_upgrade_keeps_existing_records_checklist_responses_and_soil(tmp_path, monkeypatch):
    from pathlib import Path

    from alembic import command
    from alembic.config import Config
    from test_checklists import sources
    from test_soil import body as soil_body

    url = f"sqlite:///{tmp_path / 'legacy.sqlite3'}"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    command.upgrade(config, "0008_action_display_policies")
    with TestClient(create_app(settings(url, demo_auth_enabled=False))) as legacy:
        fid = seed(legacy, {})
        record = legacy.post(f"/farms/{fid}/records", json={
            "recorded_on": "2026-11-21", "kind": "watering", "notes": "합성 기록",
        }).json()
        doc = legacy.post(f"/farms/{fid}/checklists/import", json=sources()).json()
        task = doc["items"][0]
        assert legacy.patch(f"/farms/{fid}/checklists/tasks/{task['id']}/status", json={
            "status": "done", "version": 1,
        }).status_code == 200
        assert legacy.post(f"/farms/{fid}/soil/import", json=soil_body()).status_code == 200
    command.upgrade(config, "head")
    command.upgrade(config, "head")
    with TestClient(create_app(settings(url))) as upgraded:
        header = login(upgraded, "reviewer")
        assert upgraded.get(f"/farms/{fid}/records", headers=header).json()[0]["id"] == record["id"]
        assert upgraded.get(f"/farms/{fid}/checklists/latest", headers=header).json()[
            "items"
        ][0]["status"] == "done"
        assert upgraded.get(f"/farms/{fid}/soil", headers=header).json()["version"] == 1
