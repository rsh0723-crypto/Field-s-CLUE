import io
import json
import logging
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_checklists import farm

from app import geocoding
from app.config import Settings
from app.farm_location import farm_locations
from app.main import create_app

KEY = "synthetic-address-key-not-a-credential"
ADDRESS = "합성시 시험면 테스트리 101"
LATITUDE, LONGITUDE = 36.612345, 128.765432
REAL_LOOKUP = geocoding.lookup_address


def document(**changes):
    return {
        "address_name": ADDRESS, "address_type": "REGION_ADDR",
        "x": str(LONGITUDE), "y": str(LATITUDE),
    } | changes


@pytest.fixture
def address_client(app_url, monkeypatch):
    requests = []

    def lookup(query, key):
        requests.append(query)
        assert key == KEY
        return [geocoding.AddressMatch(ADDRESS, "REGION_ADDR", LATITUDE, LONGITUDE, 91, 107)]

    monkeypatch.setattr(geocoding, "lookup_address", lookup)
    settings = Settings(_env_file=None, database_url=app_url, kakao_rest_api_key=KEY)
    with TestClient(create_app(settings)) as client:
        yield client, requests


def search(client, fid, query=ADDRESS):
    return client.post(f"/farms/{fid}/location/address-search", json={
        "query": query, "confirmed_external_lookup": True,
    })


def test_address_select_save_private_coordinates_and_version_conflict(address_client, caplog):
    caplog.set_level(logging.INFO)
    client, requests = address_client
    fid, other = farm(client), farm(client)
    base = f"/farms/{fid}/location"
    response = search(client, fid)
    assert response.status_code == 200
    candidates = response.json()
    assert len(candidates) == 1
    candidate = candidates[0]
    assert candidate["address"] == ADDRESS
    assert (candidate["grid_nx"], candidate["grid_ny"]) == (91, 107)
    token = candidate["selection_token"]
    assert len(token) >= 40
    assert client.get(base).json() is None  # Searching is not saving.
    body = {"selection_token": token, "version": 0}
    assert client.post(f"/farms/{other}/location/address", json=body).status_code == 410
    created = client.post(base + "/address", json=body)
    assert created.status_code == 200
    assert created.json() == {"grid_nx": 91, "grid_ny": 107, "version": 1}
    assert client.get(base).json() == created.json()
    assert client.post(base + "/address", json=body).status_code == 409
    assert client.post(base + "/address", json=body | {"version": 1}).json()["version"] == 2
    with Session(client.app.state.engine) as session:
        row = session.execute(select(farm_locations).where(farm_locations.c.farm_id == fid)).one()
        assert row.latitude == LATITUDE and row.longitude == LONGITUDE
    for private in (str(LATITUDE), str(LONGITUDE), KEY):
        assert private not in response.text + created.text + caplog.text
    assert ADDRESS not in created.text + caplog.text
    assert requests == [ADDRESS]


def test_expired_unknown_and_restarted_selection_requires_search(address_client, monkeypatch):
    client, _ = address_client
    fid = farm(client)
    clock = [1000.0]
    monkeypatch.setattr(geocoding.time, "monotonic", lambda: clock[0])
    token = search(client, fid).json()[0]["selection_token"]
    clock[0] += geocoding.TTL + 1
    assert client.post(f"/farms/{fid}/location/address", json={
        "selection_token": token, "version": 0,
    }).status_code == 410
    assert client.get(f"/farms/{fid}/location").json() is None
    token = search(client, fid).json()[0]["selection_token"]
    client.app.state.address_search = geocoding.AddressSearch()
    assert client.post(f"/farms/{fid}/location/address", json={
        "selection_token": token, "version": 0,
    }).status_code == 410


def test_empty_search_missing_key_errors_and_nonexistent_farm(address_client, monkeypatch):
    client, calls = address_client
    fid = farm(client)
    assert search(client, str(uuid4())).status_code == 404
    assert not calls
    monkeypatch.setattr(geocoding, "lookup_address", lambda *args: [])
    assert search(client, fid).json() == []
    client.app.state.settings.kakao_rest_api_key = Settings(
        _env_file=None, kakao_rest_api_key=""
    ).kakao_rest_api_key
    assert search(client, fid).status_code == 503
    assert client.get(f"/farms/{fid}/location").json() is None


@pytest.mark.parametrize("body", [
    {"query": ADDRESS},
    {"query": ADDRESS, "confirmed_external_lookup": False},
    {"query": "x", "confirmed_external_lookup": True},
    {"query": "x" * 201, "confirmed_external_lookup": True},
    {"query": ADDRESS + "\n", "confirmed_external_lookup": True, "extra": 1},
])
def test_validation_has_no_input_echo(address_client, body):
    client, calls = address_client
    fid = farm(client)
    response = client.post(f"/farms/{fid}/location/address-search", json=body)
    assert response.status_code == 422
    assert response.json() == {"detail": "위치 입력을 확인하세요."}
    assert ADDRESS not in response.text
    assert not calls


def test_search_rate_guard_and_cache_bound(address_client, monkeypatch):
    client, calls = address_client
    fid = farm(client)
    clock = [1000.0]
    monkeypatch.setattr(geocoding.time, "monotonic", lambda: clock[0])
    for _ in range(30):
        assert search(client, fid).status_code == 200
    assert search(client, fid).status_code == 429
    assert len(calls) == 30
    clock[0] += 61
    assert search(client, fid).status_code == 200
    guard = client.app.state.address_search
    guard._network.acquire()
    try:
        assert search(client, fid).status_code == 429
    finally:
        guard._network.release()
    for _ in range(4):
        clock[0] += 61
        for _ in range(29):
            assert search(client, fid).status_code == 200
    assert len(guard._selections) <= 100


def test_provider_contract_no_redirect_and_parcel_and_road(monkeypatch):
    raw = {"documents": [
        document(), document(),
        document(address_type="ROAD_ADDR", address_name="합성시 테스트로 101"),
        document(address_type="REGION"),
    ]}

    class Opener:
        def open(self, request, timeout):
            parsed = urlsplit(request.full_url)
            assert parsed.scheme == "https" and parsed.netloc == "dapi.kakao.com"
            assert parse_qs(parsed.query) == {"query": [ADDRESS], "size": ["10"]}
            assert KEY not in request.full_url
            assert request.get_header("Authorization") == "KakaoAK " + KEY
            assert timeout == 6
            return io.BytesIO(json.dumps(raw).encode())

    def opener(handler):
        assert handler.redirect_request(None, None, 302, "", {}, "http://unused.invalid") is None
        return Opener()

    monkeypatch.setattr(geocoding, "build_opener", opener)
    matches = geocoding.lookup_address(ADDRESS, KEY)
    assert [m.kind for m in matches] == ["REGION_ADDR", "ROAD_ADDR"]
    assert matches[0].latitude == LATITUDE
    assert str(LATITUDE) not in repr(matches[0]) and ADDRESS not in repr(matches[0])


@pytest.mark.parametrize("problem", [
    "network", "auth", "quota", "html", "no_documents", "too_big", "bad_label",
    "nan", "wrong_country", "wrong_list", "bad_item",
])
def test_provider_failures_are_safe_and_preserve_location(address_client, monkeypatch, problem):
    client, _ = address_client
    fid = farm(client)
    private_error = ADDRESS + "?key=" + KEY
    data = {"documents": [document()]}
    if problem == "bad_label":
        data["documents"][0]["address_name"] = KEY
    if problem == "nan":
        data["documents"][0]["y"] = "nan"
    if problem == "wrong_country":
        data["documents"][0]["x"] = "1"
    if problem == "wrong_list":
        data["documents"] = "not a list"
    if problem == "bad_item":
        data["documents"] = [None]
    if problem == "no_documents":
        data = {"error": private_error}
    raw = json.dumps(data).encode()
    if problem == "too_big":
        raw = b" " * (geocoding.MAX_BYTES + 1)
    if problem == "html":
        raw = private_error.encode()

    class Opener:
        def open(self, request, timeout):
            if problem == "network":
                raise URLError(private_error)
            if problem in {"auth", "quota"}:
                raise HTTPError(request.full_url, 429 if problem == "quota" else 401,
                                private_error, {}, None)
            return io.BytesIO(raw)

    monkeypatch.setattr(geocoding, "build_opener", lambda *args: Opener())
    # The fixture's fake lookup is replaced with the real bounded parser, still fake transport.
    monkeypatch.setattr(geocoding, "lookup_address", REAL_LOOKUP)
    response = search(client, fid)
    assert response.status_code == (429 if problem == "quota" else 502)
    assert ADDRESS not in response.text and KEY not in response.text
    assert client.get(f"/farms/{fid}/location").json() is None
