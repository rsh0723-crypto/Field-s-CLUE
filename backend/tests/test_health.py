from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def client():
    return TestClient(create_app(Settings(_env_file=None)))


def test_health_without_external_services():
    response = client().get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "fields-clue-api"}


def test_local_frontend_origin_is_allowed():
    response = client().options(
        "/health",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:3000"


def test_unknown_origin_is_not_allowed():
    response = client().options(
        "/health",
        headers={
            "Origin": "https://untrusted.example",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert response.status_code == 400
    assert "access-control-allow-origin" not in response.headers


def test_json_responses_declare_utf8(app_url):
    from test_records import connect

    with connect(app_url) as client:
        ok = client.get("/health")
        missing = client.get("/farms/00000000-0000-0000-0000-000000000000")
    assert ok.headers["content-type"] == "application/json; charset=utf-8"
    assert missing.headers["content-type"] == "application/json; charset=utf-8"
