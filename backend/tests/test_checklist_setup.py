import io
import json
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from test_checklists import NOW, farm, sources
from test_records import connect

from app import checklist_setup as setup
from app import checklists
from app.database import database_engine
from app.models import ChecklistBatch, ChecklistChange, ChecklistTask

KEY = "synthetic-credential-for-tests"


@pytest.fixture
def prepared(app_url, monkeypatch):
    monkeypatch.setattr(setup, "utc_now", lambda: NOW)
    monkeypatch.setattr(checklists, "utc_now", lambda: NOW)
    with connect(app_url) as client:
        fid = farm(client)
        assert client.patch(
            f"/farms/{fid}/location",
            json={"latitude": 36.6186161, "longitude": 128.7696344, "version": 0},
        ).status_code == 200
        engine = database_engine(app_url)
        try:
            yield client, fid, engine
        finally:
            engine.dispose()


def fake_sources(monkeypatch):
    calls = []

    def ncpms(key):
        calls.append("ncpms")
        assert key == KEY
        return sources()["ncpms"]

    def forecast(key, nx, ny, issued):
        calls.append("forecast")
        assert key == KEY
        assert (nx, ny) == (91, 107)
        return sources(True, issued.strftime("%H%M"))["forecast"]

    monkeypatch.setattr(setup, "fetch_ncpms", ncpms)
    monkeypatch.setattr(setup, "fetch_forecast", forecast)
    return calls


def counts(engine):
    with Session(engine) as session:
        return [session.scalar(select(func.count()).select_from(table)) for table in (
            ChecklistBatch, ChecklistTask, ChecklistChange,
        )]


def test_initial_collection_persists_and_repeated_run_preserves_responses(prepared, monkeypatch):
    client, fid, engine = prepared
    calls = fake_sources(monkeypatch)
    assert setup.initial_checklist(engine, fid, KEY, KEY, NOW) == "created"
    path = f"/farms/{fid}/checklists"
    doc = client.get(path + "/latest").json()
    assert doc["official_prediction"] is False
    assert doc["forecast"]["source"] == "kma_api"
    assert doc["forecast"]["collected_at_kst"] == NOW.isoformat()
    assert doc["forecast"]["rain_points"] == 3
    assert doc["items"][0]["evidence"]["source"] == "NCPMS"
    assert doc["items"][0]["evidence"]["collected_at_kst"] == NOW.isoformat()
    assert KEY not in json.dumps(doc)
    item = doc["items"][0]
    client.patch(path + f"/tasks/{item['id']}/status", json={"status": "done", "version": 1})
    before = counts(engine)
    assert setup.initial_checklist(engine, fid, "", "", NOW) == "already_exists"
    assert client.get(path + "/latest").json()["items"][0]["status"] == "done"
    assert counts(engine) == before
    assert calls == ["ncpms", "forecast"]


@pytest.mark.parametrize("problem", ["missing_farm", "no_location", "no_key"])
def test_prerequisites_make_no_requests_and_no_writes(prepared, monkeypatch, problem):
    client, fid, engine = prepared
    if problem == "missing_farm":
        fid = str(uuid4())
    if problem == "no_location":
        fid = farm(client, "다른 합성밭")
    calls = fake_sources(monkeypatch)
    with pytest.raises(setup.SetupError):
        setup.initial_checklist(engine, fid, KEY, "" if problem == "no_key" else KEY, NOW)
    assert calls == []
    assert counts(engine) == [0, 0, 0]


@pytest.mark.parametrize("problem", ["ncpms", "forecast", "wrong_grid", "wrong_release", "partial"])
def test_provider_failure_never_leaves_partial_checklist(prepared, monkeypatch, problem):
    _, fid, engine = prepared
    fake_sources(monkeypatch)
    if problem == "ncpms":
        def bad_ncpms(key):
            raise setup.SetupError("합성 연결 실패")
        monkeypatch.setattr(setup, "fetch_ncpms", bad_ncpms)
    else:
        def bad_forecast(*args):
            if problem == "forecast":
                raise setup.ForecastError("합성 예보 실패")
            data = sources(True, "1100")["forecast"]
            rows = data["response"]["body"]["items"]["item"]
            if problem == "wrong_grid":
                for row in rows:
                    row["nx"] = 92
            elif problem == "wrong_release":
                for row in rows:
                    row["baseTime"] = "0800"
            elif problem == "partial":
                rows.pop()
            return data
        monkeypatch.setattr(setup, "fetch_forecast", bad_forecast)
    with pytest.raises((setup.SetupError, setup.ForecastError)):
        setup.initial_checklist(engine, fid, KEY, KEY, NOW)
    assert counts(engine) == [0, 0, 0]


def test_location_change_during_request_aborts(prepared, monkeypatch):
    client, fid, engine = prepared
    fake_sources(monkeypatch)

    def changed(*args):
        assert client.patch(f"/farms/{fid}/location", json={
            "latitude": 36.7, "longitude": 128.8, "version": 1,
        }).status_code == 200
        return sources(True, "1100")["forecast"]

    monkeypatch.setattr(setup, "fetch_forecast", changed)
    with pytest.raises(setup.SetupError, match="위치가 변경"):
        setup.initial_checklist(engine, fid, KEY, KEY, NOW)
    assert counts(engine) == [0, 0, 0]


def test_concurrent_import_is_preserved(prepared, monkeypatch):
    client, fid, engine = prepared
    fake_sources(monkeypatch)

    def changed(*args):
        assert client.post(f"/farms/{fid}/checklists/import", json=sources()).status_code == 200
        return sources(True, "1100")["forecast"]

    monkeypatch.setattr(setup, "fetch_forecast", changed)
    assert setup.initial_checklist(engine, fid, KEY, KEY, NOW) == "already_exists"
    assert counts(engine) == [1, 2, 2]


def test_ncpms_https_contract_and_whitelist(monkeypatch):
    service = sources()["ncpms"]["service"] | {
        "sickKey": "D00000195", "apiKey": KEY, "oriImg": "http://unused.invalid",
    }

    class Opener:
        def open(self, request, timeout):
            parsed = urlsplit(request.full_url)
            assert parsed.scheme == "https"
            assert parsed.netloc == "ncpms.rda.go.kr"
            assert timeout == 10
            assert parse_qs(parsed.query) == {
                "apiKey": [KEY], "serviceCode": ["SVC05"], "sickKey": ["D00000195"],
            }
            return io.BytesIO(json.dumps({"service": service}).encode("utf-8-sig"))

    def opener(handler):
        assert handler.redirect_request(None, None, 302, "", {}, "http://unused.invalid") is None
        return Opener()

    monkeypatch.setattr(setup, "build_opener", opener)
    result = setup.fetch_ncpms(KEY)
    assert set(result["service"]) == {
        "cropName", "sickNameKor", "symptoms", "developmentCondition",
    }
    assert KEY not in json.dumps(result)


@pytest.mark.parametrize("problem", [
    "html", "error", "wrong_crop", "wrong_key", "empty", "secret", "large", "network",
])
def test_ncpms_rejects_bad_response_without_secret_echo(monkeypatch, problem):
    data = sources()["ncpms"]
    if problem == "wrong_crop":
        data["service"]["cropName"] = "다른 작물"
    if problem == "wrong_key":
        data["service"]["sickKey"] = "D_OTHER"
    if problem == "empty":
        data["service"]["symptoms"] = "<br>"
    if problem == "secret":
        data["service"]["symptoms"] = KEY
    raw = json.dumps(data).encode()
    if problem == "html":
        raw = b"<html>" + KEY.encode()
    if problem == "error":
        raw = json.dumps({"error": KEY}).encode()
    if problem == "large":
        raw = b" " * (setup.MAX_BYTES + 1)

    class Opener:
        def open(self, *args, **kwargs):
            if problem == "network":
                raise URLError("https://example.invalid/?apiKey=" + KEY)
            return io.BytesIO(raw)

    monkeypatch.setattr(setup, "build_opener", lambda *args: Opener())
    with pytest.raises(setup.SetupError) as error:
        setup.fetch_ncpms(KEY)
    assert KEY not in str(error.value)


def test_cli_list_and_setup_safe_output(prepared, monkeypatch, capsys):
    _, fid, engine = prepared
    fake_sources(monkeypatch)
    monkeypatch.setenv("NCPMS_OPENAPI_KEY", KEY)
    monkeypatch.setenv("ShortTerm_Forecast_OPENAPI_KEY", KEY)
    assert setup.main(["--list-farms"]) == 0
    output = capsys.readouterr().out
    assert fid in output and "91,107" in output
    assert "36.6186161" not in output and KEY not in output
    assert setup.main(["--farm-id", fid]) == 0
    assert "점검표를 저장" in capsys.readouterr().out
    assert counts(engine) == [1, 3, 3]


def test_cli_missing_key_safe_failure(prepared, monkeypatch, capsys):
    _, fid, engine = prepared
    monkeypatch.setenv("NCPMS_OPENAPI_KEY", "")
    monkeypatch.setenv("ShortTerm_Forecast_OPENAPI_KEY", KEY)
    assert setup.main(["--farm-id", fid]) == 1
    error = capsys.readouterr().err
    assert "NCPMS_OPENAPI_KEY" in error and KEY not in error
    assert counts(engine) == [0, 0, 0]


def test_file_evidence_without_ncpms_key_and_refresh_keeps_provenance(
    prepared, monkeypatch, tmp_path,
):
    from datetime import timedelta

    from pydantic import SecretStr

    from app import refresh

    client, fid, engine = prepared
    calls = fake_sources(monkeypatch)
    path = tmp_path / "detail.json"
    path.write_text(json.dumps(sources()["ncpms"]), encoding="utf-8-sig")
    assert setup.initial_checklist(engine, fid, "", KEY, NOW, path) == "created"
    assert calls == ["forecast"]  # No NCPMS network request, including failed fallback requests.
    base = f"/farms/{fid}/checklists"
    doc = client.get(base + "/latest").json()
    evidence = doc["items"][0]["evidence"]
    assert evidence["source_mode"] == "operator_file"
    assert evidence["source_collected_at"] == "unknown"
    assert evidence["imported_at_kst"] == NOW.isoformat()
    assert "collected_at_kst" not in evidence
    monkeypatch.setattr(checklists, "utc_now", lambda: NOW + timedelta(hours=4))
    client.app.state.settings.forecast_api_key = SecretStr(KEY)
    monkeypatch.setattr(refresh, "fetch_forecast", lambda key, nx, ny, issued:
                        sources(True, issued.strftime("%H%M"))["forecast"])
    updated = client.post(base + "/refresh", json={"batch_id": doc["id"]})
    assert updated.status_code == 200
    assert updated.json()["refresh_result"] == "updated"
    assert updated.json()["items"][0]["evidence"] == evidence


@pytest.mark.parametrize("problem", ["missing", "json", "crop", "empty", "large"])
def test_file_failure_makes_no_requests_and_no_writes(prepared, monkeypatch, tmp_path, problem):
    _, fid, engine = prepared
    calls = fake_sources(monkeypatch)
    path = tmp_path / "detail.json"
    data = sources()["ncpms"]
    if problem == "crop":
        data["service"]["cropName"] = "다른 작물"
    if problem == "empty":
        data["service"]["symptoms"] = ""
    if problem != "missing":
        path.write_text(json.dumps(data), encoding="utf-8")
    if problem == "json":
        path.write_text("not JSON", encoding="utf-8")
    if problem == "large":
        path.write_bytes(b" " * (setup.MAX_BYTES + 1))
    with pytest.raises(setup.SetupError):
        setup.initial_checklist(engine, fid, "", KEY, NOW, path)
    assert calls == []
    assert counts(engine) == [0, 0, 0]


def test_cli_file_mode_and_no_unneeded_file_read(prepared, monkeypatch, capsys, tmp_path):
    _, fid, engine = prepared
    fake_sources(monkeypatch)
    path = tmp_path / "detail.json"
    path.write_text(json.dumps(sources()["ncpms"]), encoding="utf-8")
    monkeypatch.setenv("NCPMS_OPENAPI_KEY", "")
    monkeypatch.setenv("ShortTerm_Forecast_OPENAPI_KEY", KEY)
    assert setup.main(["--farm-id", fid, "--ncpms-file", str(path)]) == 0
    assert "점검표를 저장" in capsys.readouterr().out
    path.unlink()
    assert setup.main(["--farm-id", fid, "--ncpms-file", str(path)]) == 0
    assert "이미 점검표" in capsys.readouterr().out
    assert counts(engine) == [1, 3, 3]


def test_ncpms_404_suggests_file_without_credentials(monkeypatch):
    class Opener:
        def open(self, request, timeout):
            raise HTTPError(request.full_url, 404, KEY, {}, None)

    monkeypatch.setattr(setup, "build_opener", lambda *args: Opener())
    with pytest.raises(setup.SetupError, match="--ncpms-file") as error:
        setup.fetch_ncpms(KEY)
    assert "404" in str(error.value) and KEY not in str(error.value)
