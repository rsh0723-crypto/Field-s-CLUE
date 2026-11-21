"""WP14 record drafts: rules only, nothing saved before confirmation, synthetic data."""

from datetime import date

import pytest
from test_records import connect

from app import record_drafts

TODAY = date(2026, 11, 21)  # Saturday


@pytest.fixture
def client(app_url, monkeypatch):
    monkeypatch.setattr(record_drafts, "kst_today", lambda: TODAY)
    with connect(app_url) as test_client:
        yield test_client


def make_farm(client, name="합성 기록밭"):
    return client.post("/farms", json={"name": name, "planted_on": "2026-05-02"}).json()["id"]


def preview(client, farm, **body):
    return client.post(f"/farms/{farm}/record-drafts", json=body)


def test_ready_draft_is_not_saved_until_confirmed(client):
    farm = make_farm(client)
    response = preview(client, farm, text="그제 아랫줄 고추에 물 줬어")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ready" and data["mode"] == "rules"
    assert data["draft"] == {
        "recorded_on": "2026-11-19",
        "kind": "watering",
        "notes": "그제 아랫줄 고추에 물 줬어",
        "status": "done",
        "kind_label": "물주기",
    }
    assert client.get(f"/farms/{farm}/records").json() == []

    path = f"/farms/{farm}/record-drafts/confirm"
    assert (
        client.post(path, json={"draft_token": data["draft_token"], "confirmed": False}).status_code
        == 422
    )
    saved = client.post(path, json={"draft_token": data["draft_token"], "confirmed": True})
    assert saved.status_code == 201
    again = client.post(path, json={"draft_token": data["draft_token"], "confirmed": True})
    assert again.json()["id"] == saved.json()["id"]
    records = client.get(f"/farms/{farm}/records").json()
    assert len(records) == 1 and records[0]["kind"] == "watering"
    history = client.get(f"/farms/{farm}/records/{records[0]['id']}/history").json()
    assert [item["status"] for item in history] == ["done"]


def test_pesticide_text_is_kept_verbatim_without_suggestion(client):
    farm = make_farm(client)
    text = "11월 20일 합성약제A 1000배로 방제함"
    data = preview(client, farm, text=text).json()
    assert data["draft"]["kind"] == "spraying"
    assert data["draft"]["notes"] == text
    assert "합성약제A" not in str({k: v for k, v in data.items() if k != "draft"})


def test_ambiguous_date_asks_one_question_and_accepts_choice(client):
    farm = make_farm(client)
    data = preview(client, farm, text="작년 이맘때처럼 비료 줬어").json()
    assert data["status"] == "needs_input" and data["question_kind"] == "date"
    assert data["draft_token"] is None and data["question"]
    chosen = preview(
        client, farm, text="작년 이맘때처럼 비료 줬어", recorded_on="2026-11-18"
    ).json()
    assert chosen["status"] == "ready" and chosen["draft"]["recorded_on"] == "2026-11-18"
    assert chosen["draft"]["kind"] == "fertilizing"


def test_range_and_unknown_or_mixed_kind_need_input(client):
    farm = make_farm(client)
    ranged = preview(client, farm, text="11월 3일부터 11월 5일까지 물 줬어").json()
    assert ranged["question_kind"] == "date"
    unknown = preview(client, farm, text="어제 밭 둘러봄").json()
    assert unknown["question_kind"] == "kind" and len(unknown["kind_options"]) == 5
    mixed = preview(client, farm, text="어제 잎에 반점 보여서 방제함").json()
    assert set(mixed["detected_kinds"]) == {"spraying", "symptom"}
    assert mixed["question_kind"] == "kind"
    picked = preview(client, farm, text="어제 잎에 반점 보여서 방제함", kind="symptom").json()
    assert picked["status"] == "ready" and picked["draft"]["kind"] == "symptom"


def test_symptom_sentence_from_voice_input(client):
    farm = make_farm(client)
    data = preview(client, farm, text="그제 비 오고 나서 고추 열매에 둥근 점이 생겼어").json()
    assert data["status"] == "ready"
    assert data["draft"]["kind"] == "symptom" and data["draft"]["recorded_on"] == "2026-11-19"


def test_token_is_bound_to_farm_and_signature(client):
    farm, other = make_farm(client), make_farm(client, "다른 합성밭")
    token = preview(client, farm, text="오늘 물 줬어").json()["draft_token"]
    confirm = "/farms/{}/record-drafts/confirm"
    moved = client.post(confirm.format(other), json={"draft_token": token, "confirmed": True})
    assert moved.status_code == 404
    head, signature = token.split(".")
    forged = f"{head}.{'0' * 64}"
    assert (
        client.post(
            confirm.format(farm), json={"draft_token": forged, "confirmed": True}
        ).status_code
        == 422
    )
    assert client.get(f"/farms/{other}/records").json() == []


def test_errors_do_not_echo_private_text(client):
    farm = make_farm(client)
    secret = "홍길동 010-0000-0000 " + "가" * 600
    response = preview(client, farm, text=secret)
    assert response.status_code == 422 and "홍길동" not in response.text
    missing = preview(client, "00000000-0000-0000-0000-000000000000", text="오늘 물 줬어")
    assert missing.status_code == 404


def test_kind_rules_do_not_fire_on_unrelated_words():
    assert record_drafts.detect_kinds("점심 먹고 밭 둘러봄") == []
    assert record_drafts.detect_kinds("비 오고 나서 물러짐") == ["symptom"]
