"""Visitor farms: nickname entry, own farms to write, shared demo farms to read, others hidden."""

import pytest
from fastapi.testclient import TestClient
from test_demo_access import login, settings

from app.main import create_app

FARM = {"name": "합성 밭", "planted_on": "2026-04-01"}
RECORD = {"recorded_on": "2026-11-20", "kind": "watering", "notes": "합성 기록"}


def visit(client, nickname="합성방문자", pin="1234"):
    response = client.post("/auth/visit", json={"nickname": nickname, "pin": pin})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["role"] == "visitor" and body["nickname"] == nickname
    return {"Authorization": "Bearer " + body["access_token"]}


@pytest.fixture
def demo(app_url):
    app = create_app(settings(app_url, demo_public_review_enabled=True, demo_visitor_farm_limit=2,
                              demo_visitor_ai_daily_limit=1))
    with TestClient(app) as client:
        admin = login(client)
        shared = client.post("/farms", headers=admin, json={**FARM, "name": "공용 합성 밭"}).json()
        yield client, admin, shared["id"]


def test_visitor_reads_shared_farms_and_writes_only_its_own(demo):
    client, _, shared = demo
    me = visit(client)
    session = client.get("/auth/session", headers=me).json()
    assert session["role"] == "visitor" and session["nickname"] == "합성방문자"
    entered = client.post("/auth/visit", json={"nickname": "x", "pin": "0000"}).json()
    assert "visitor_id" not in entered

    listed = client.get("/farms", headers=me).json()
    summary = [(f["name"], f["shared"], f["editable"]) for f in listed]
    assert summary == [("공용 합성 밭", True, False)]
    mine = client.post("/farms", headers=me, json={**FARM, "name": "내 합성 밭"}).json()
    assert mine["shared"] is False and mine["editable"] is True

    assert client.post(f"/farms/{mine['id']}/records", headers=me, json=RECORD).status_code == 201
    blocked = client.post(f"/farms/{shared}/records", headers=me, json=RECORD)
    assert blocked.status_code == 403 and "공용 데모 밭은 읽기 전용" in blocked.json()["detail"]
    assert client.get(f"/farms/{shared}/records", headers=me).status_code == 200


def test_other_visitors_farms_are_hidden_from_everyone_but_the_owner_and_admin(demo):
    client, admin, shared = demo
    alice, bob = visit(client, "앨리스"), visit(client, "밥")
    farm = client.post("/farms", headers=alice, json={**FARM, "name": "앨리스 밭"}).json()["id"]
    reviewer = {"Authorization": "Bearer " + client.post("/auth/review").json()["access_token"]}

    assert [f["name"] for f in client.get("/farms", headers=bob).json()] == ["공용 합성 밭"]
    assert [f["name"] for f in client.get("/farms", headers=reviewer).json()] == ["공용 합성 밭"]
    for headers in (bob, reviewer):
        assert client.get(f"/farms/{farm}/records", headers=headers).status_code == 404
    assert client.post(f"/farms/{farm}/records", headers=bob, json=RECORD).status_code == 404

    everything = {f["name"]: f for f in client.get("/farms", headers=admin).json()}
    assert set(everything) == {"공용 합성 밭", "앨리스 밭"}
    assert everything["앨리스 밭"]["shared"] is False
    assert everything["앨리스 밭"]["editable"] is True
    assert client.post(f"/farms/{farm}/records", headers=admin, json=RECORD).status_code == 201


def test_visitor_limits(demo):
    client, _, shared = demo
    me = visit(client)
    ids = [client.post("/farms", headers=me, json=FARM).json()["id"] for _ in range(2)]
    third = client.post("/farms", headers=me, json=FARM)
    assert third.status_code == 429 and "2개까지" in third.json()["detail"]
    # AI questions: one per visitor per day in this test (rule answers stay free via GET).
    path, question = f"/farms/{ids[0]}/ask", {"question": "과실은?"}
    assert client.post(path, headers=me, json=question).status_code == 200
    assert client.post(path, headers=me, json=question).status_code == 429
    assert client.get(path, headers=me, params={"q": "과실은?"}).status_code == 200
    # Writes outside a farm are not open to visitors.
    assert client.post("/knowledge/references", headers=me).status_code == 403


def test_visit_input_and_switch(app_url):
    off = create_app(settings(app_url, demo_public_review_enabled=True, demo_visitor_enabled=False))
    with TestClient(off) as client:
        body = {"nickname": "합성", "pin": "1234"}
        assert client.post("/auth/visit", json=body).status_code == 404
    with TestClient(create_app(settings(app_url, demo_public_review_enabled=True))) as client:
        for bad in ({"nickname": "", "pin": "1234"}, {"nickname": "   ", "pin": "1234"},
                    {"nickname": "x" * 25, "pin": "1234"}, {"nickname": "a\nb", "pin": "1234"},
                    {"nickname": "ok"}, {"nickname": "ok", "pin": "123"},
                    {"nickname": "ok", "pin": "12a4"}, {}):
            assert client.post("/auth/visit", json=bad).status_code == 422
        for free in ("고추 농부 🌶️", "<b>밭</b>", "Kim's farm!", "a" * 24):
            body = {"nickname": free, "pin": "1234"}
            assert client.post("/auth/visit", json=body).json()["nickname"] == free


def test_visitor_sessions_end_when_the_admin_password_changes(app_url):
    with TestClient(create_app(settings(app_url, demo_public_review_enabled=True))) as client:
        me = visit(client)
        assert client.get("/farms", headers=me).status_code == 200
    changed = settings(app_url, demo_public_review_enabled=True,
                       demo_admin_password="another-synthetic-admin-password")
    with TestClient(create_app(changed)) as client:
        assert client.get("/farms", headers=me).status_code == 401


def test_only_the_fixed_demo_is_shared_once_it_exists(demo, app_url):
    from app.database import database_engine
    from app.demo_access import FIXED_DEMO_FARM_ID
    from app.demo_fixture import FARM_ID, create_fixture

    assert FIXED_DEMO_FARM_ID == FARM_ID
    client, admin, extra = demo
    create_fixture(database_engine(app_url))
    reviewer = {"Authorization": "Bearer " + client.post("/auth/review").json()["access_token"]}
    me = visit(client)
    mine = client.post("/farms", headers=me, json={**FARM, "name": "내 합성 밭"}).json()["id"]

    def ids(headers):
        return {farm["id"] for farm in client.get("/farms", headers=headers).json()}

    assert ids(reviewer) == {FARM_ID}
    assert ids(me) == {FARM_ID, mine}
    assert {FARM_ID, extra} <= ids(admin)
    for who in (reviewer, me):
        assert client.get(f"/farms/{extra}/records", headers=who).status_code == 404
        assert client.get(f"/farms/{FARM_ID}/records", headers=who).status_code == 200
    assert client.get(f"/farms/{extra}/records", headers=admin).status_code == 200


def test_same_nickname_and_number_bring_back_the_same_farms(demo):
    client, _, _ = demo
    first = client.post("/auth/visit", json={"nickname": "Gochu Farmer", "pin": "2468"}).json()
    assert first["created"] is True
    me = {"Authorization": "Bearer " + first["access_token"]}
    mine = client.post("/farms", headers=me, json={**FARM, "name": "첫 밭"}).json()["id"]
    second = client.post("/farms", headers=me, json={**FARM, "name": "둘째 밭"}).json()["id"]
    client.post("/auth/logout", headers=me)

    again = client.post("/auth/visit", json={"nickname": "gochu  farmer", "pin": "2468"}).json()
    assert again["created"] is False and again["nickname"] == "Gochu Farmer"
    back = {"Authorization": "Bearer " + again["access_token"]}
    own = {f["id"] for f in client.get("/farms", headers=back).json() if f["editable"]}
    assert own == {mine, second}

    wrong = client.post("/auth/visit", json={"nickname": "Gochu Farmer", "pin": "1111"})
    assert wrong.status_code == 401 and "숫자 4자리" in wrong.json()["detail"]
    stranger = visit(client, "다른 농부", "2468")
    assert not any(f["editable"] for f in client.get("/farms", headers=stranger).json())


def test_wrong_numbers_lock_the_nickname_for_a_while(demo, app_url):
    from sqlalchemy import select

    from app.database import database_engine
    from app.demo_access import farmers

    client, _, _ = demo
    visit(client, "잠금농부", "1357")
    wrong = {"nickname": "잠금농부", "pin": "0000"}
    for _ in range(5):
        assert client.post("/auth/visit", json=wrong).status_code == 401
    locked = client.post("/auth/visit", json={"nickname": "잠금농부", "pin": "1357"})
    assert locked.status_code == 429 and "10분" in locked.json()["detail"]
    with database_engine(app_url).connect() as connection:
        stored = connection.scalar(select(farmers.c.pin_hash))
    assert "1357" not in stored and stored.startswith("pbkdf2_sha256$")
