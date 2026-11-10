import copy
import io
from datetime import datetime
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient
from test_checklists import NOW, farm, sources

from app import checklists, forecast, refresh
from app.config import Settings
from app.main import create_app


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    monkeypatch.setattr(checklists, "utc_now", lambda: NOW)


def client_for(url, key="fake-key-not-a-real-credential"):
    return TestClient(
        create_app(Settings(_env_file=None, database_url=url, ShortTerm_Forecast_OPENAPI_KEY=key))
    )


def setup_batch(client, rain=True):
    fid = farm(client)
    base = f"/farms/{fid}/checklists"
    doc = client.post(base + "/import", json=sources(rain)).json()
    return base, doc


def test_refresh_reuses_grid_evidence_preserves_status_and_caches(app_url, monkeypatch):
    calls = []

    def fake_fetch(key, nx, ny, issued):
        calls.append((nx, ny, issued))
        assert key == "fake-key-not-a-real-credential"
        return sources(True, issued.strftime("%H%M"))["forecast"]

    monkeypatch.setattr(refresh, "fetch_forecast", fake_fetch)
    with client_for(app_url) as client:
        base, old = setup_batch(client)
        for item in old["items"]:
            assert (
                client.patch(
                    base + f"/tasks/{item['id']}/status", json={"status": "done", "version": 1}
                ).status_code
                == 200
            )
        result = client.post(base + "/refresh", json={"batch_id": old["id"]})
        assert result.status_code == 200, result.text
        doc = result.json()
        assert doc["refresh_result"] == "updated"
        assert [i["status"] for i in doc["items"]] == ["done", "done", "pending"]
        assert doc["items"][0]["evidence"] == old["items"][0]["evidence"]
        assert doc["forecast"]["source"] == "kma_api"
        assert doc["forecast"]["issued_at_kst"] == "2026-11-08T11:00:00+09:00"
        cached = client.post(base + "/refresh", json={"batch_id": doc["id"]}).json()
        assert cached["refresh_result"] == "already_current"
        assert cached["id"] == doc["id"]
        assert len(calls) == 1
        assert calls[0][:2] == (91, 107)
        # A browser with the old batch cannot refresh a different, newer batch.
        assert client.post(base + "/refresh", json={"batch_id": old["id"]}).status_code == 409
    with client_for(app_url) as restarted:
        assert restarted.get(base + "/latest").json()["items"][0]["status"] == "done"


def test_missing_key_and_initial_import_requirement(app_url, monkeypatch):
    def unexpected(*args):
        pytest.fail("network must not be called")

    monkeypatch.setattr(refresh, "fetch_forecast", unexpected)
    with client_for(app_url, key="") as client:
        fid = farm(client)
        base = f"/farms/{fid}/checklists"
        assert client.post(base + "/refresh", json={"batch_id": fid}).status_code == 409
        old = client.post(base + "/import", json=sources()).json()
        failed = client.post(base + "/refresh", json={"batch_id": old["id"]})
        assert failed.status_code == 503
        assert "ShortTerm_Forecast_OPENAPI_KEY" in failed.text
        assert client.get(base + "/latest").json()["id"] == old["id"]


@pytest.mark.parametrize("failure", ["provider", "invalid", "expired"])
def test_failure_preserves_old_batch_and_throttles(app_url, monkeypatch, failure):
    def fake_fetch(*args):
        if failure == "provider":
            raise forecast.ForecastError("테스트 연결 실패")
        result = sources(True, "1100")["forecast"]
        if failure == "invalid":
            result["response"]["body"]["totalCount"] = 999
        else:
            for row in result["response"]["body"]["items"]["item"]:
                row["fcstDate"] = "20261108"
                row["fcstTime"] = "1130"
        return result

    monkeypatch.setattr(refresh, "fetch_forecast", fake_fetch)
    with client_for(app_url) as client:
        base, old = setup_batch(client)
        body = {"batch_id": old["id"]}
        assert client.post(base + "/refresh", json=body).status_code == 502
        assert client.get(base + "/latest").json()["id"] == old["id"]
        assert client.post(base + "/refresh", json=body).status_code == 429


def test_inflight_lock_and_wrong_farm(app_url, monkeypatch):
    app = create_app(
        Settings(_env_file=None, database_url=app_url, ShortTerm_Forecast_OPENAPI_KEY="fake")
    )
    with TestClient(app) as client:
        base, old = setup_batch(client)
        other = farm(client)
        assert (
            client.post(
                f"/farms/{other}/checklists/refresh", json={"batch_id": old["id"]}
            ).status_code
            == 409
        )
        app.state.refresh_guard.lock.acquire()
        try:
            assert client.post(base + "/refresh", json={"batch_id": old["id"]}).status_code == 429
        finally:
            app.state.refresh_guard.lock.release()


def test_release_boundaries():
    assert forecast.release_time(
        datetime.fromisoformat("2026-11-09T00:30:00+09:00")
    ).isoformat() == ("2026-11-08T23:00:00+09:00")
    assert forecast.release_time(datetime.fromisoformat("2026-11-09T03:00:00+09:00")).hour == 2
    assert forecast.release_time(datetime.fromisoformat("2026-11-09T02:59:59+09:00")).hour == 23
    assert forecast.release_time(NOW.astimezone(checklists.UTC)).hour == 11


def test_pagination_encoded_key_and_numeric_dates(monkeypatch):
    raw = sources(True, "1100")["forecast"]
    rows = raw["response"]["body"]["items"]["item"]
    for row in rows:
        row["baseDate"] = int(row["baseDate"])
        row["fcstDate"] = int(row["fcstDate"])
        row["fcstTime"] = int(row["fcstTime"])
    seen = []

    def page(params, timeout):
        seen.append(params)
        assert params["serviceKey"] == "fake+key=value/"
        assert 0 < timeout <= 8
        result = copy.deepcopy(raw)
        result["response"]["body"]["items"]["item"] = (
            rows[:7] if params["pageNo"] == 1 else rows[7:]
        )
        return result

    monkeypatch.setattr(forecast, "download_page", page)
    issued = forecast.release_time(NOW)
    result = forecast.fetch_forecast("fake%2Bkey%3Dvalue%2F", 91, 107, issued)
    assert len(result["response"]["body"]["items"]["item"]) == 15
    assert len(seen) == 2
    assert seen[0]["base_time"] == "1100"


@pytest.mark.parametrize("kind", ["no_data", "mixed_grid", "mixed_release", "partial", "malformed"])
def test_provider_validation(monkeypatch, kind):
    def page(params, timeout):
        result = sources(True, "1100")["forecast"]
        body = result["response"]["body"]
        if kind == "no_data":
            result["response"]["header"]["resultCode"] = "03"
        elif kind == "mixed_grid":
            body["items"]["item"][0]["nx"] = 90
        elif kind == "mixed_release":
            body["items"]["item"][0]["baseTime"] = "0800"
        elif kind == "partial":
            body["totalCount"] = 20000
        else:
            return {"bad": True}
        return result

    monkeypatch.setattr(forecast, "download_page", page)
    with pytest.raises(forecast.ForecastError):
        forecast.fetch_forecast("fake", 91, 107, forecast.release_time(NOW))


def test_https_encoding_no_redirect_and_no_credential_errors(monkeypatch):
    class Opener:
        def open(self, request, timeout):
            parts = urlsplit(request.full_url)
            assert parts.scheme == "https" and parts.hostname == "apis.data.go.kr"
            assert parse_qs(parts.query)["serviceKey"] == ["fake+key=value/"]
            raise HTTPError(request.full_url, 401, "fake+key=value/", {}, None)

    def builder(handler):
        assert isinstance(handler, forecast.NoRedirect)
        assert handler.redirect_request(None, None, 302, None, None, "http://other") is None
        return Opener()

    monkeypatch.setattr(forecast, "build_opener", builder)
    with pytest.raises(forecast.ForecastError) as exc:
        forecast.download_page({"serviceKey": "fake+key=value/"}, 1)
    assert "fake" not in str(exc.value) and "https" not in str(exc.value)


@pytest.mark.parametrize(
    "content",
    [
        b"<OpenAPI_ServiceResponse><returnAuthMsg>SERVICE_KEY_IS_NOT_REGISTERED_ERROR</returnAuthMsg></OpenAPI_ServiceResponse>",
        b'<!DOCTYPE x [<!ENTITY x "bad">]><x>&x;</x>',
        b"<broken",
        b"not JSON",
        b"[]",
        b"x" * (forecast.MAX_PAGE_BYTES + 1),
    ],
)
def test_provider_bad_body(monkeypatch, content):
    class Response(io.BytesIO):
        pass

    class Opener:
        def open(self, *args, **kwargs):
            return Response(content)

    monkeypatch.setattr(forecast, "build_opener", lambda *args: Opener())
    with pytest.raises(forecast.ForecastError):
        forecast.download_page({"serviceKey": "fake"}, 1)


def test_transport_timeout_is_safe(monkeypatch):
    class Opener:
        def open(self, *args, **kwargs):
            raise URLError("fake-secret-in-transport")

    monkeypatch.setattr(forecast, "build_opener", lambda *args: Opener())
    with pytest.raises(forecast.ForecastError) as exc:
        forecast.download_page({"serviceKey": "fake"}, 1)
    assert "fake-secret" not in str(exc.value)


def test_settings_key_alias_is_masked():
    settings = Settings(_env_file=None, ShortTerm_Forecast_OPENAPI_KEY="fake-secret")
    assert settings.forecast_api_key.get_secret_value() == "fake-secret"
    assert "fake-secret" not in repr(settings)
