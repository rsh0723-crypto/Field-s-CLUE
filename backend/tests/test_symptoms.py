"""Symptom check on the committed official passages and reviewed relations; fake model only."""

import base64
import csv
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import func, select
from test_checklists import farm
from test_demo_access import login, settings
from test_records import connect

from app.cases.models import case_observations, case_weather_snapshots, cases
from app.database import database_engine
from app.knowledge.official_passages import load as load_passages
from app.knowledge.official_passages import read_manifest
from app.knowledge.relation_drafts import load as load_relations
from app.knowledge.relation_drafts import review
from app.main import create_app
from app.models import Record

NOW = datetime(2026, 11, 23, 3, tzinfo=UTC)
OFFICIAL = Path(__file__).resolve().parents[1] / "data" / "official"
SPOT = "CLUE_FRUIT_SUNKEN_ROUND_SPOT"


def prepare(app_url, reviewed=True):
    engine = database_engine(app_url)
    for path in sorted(OFFICIAL.glob("*.json")):
        load_passages(engine, read_manifest(path), now=NOW)
    relation_csv = OFFICIAL / "relations-pepper-anthracnose.csv"
    load_relations(engine, relation_csv)
    if reviewed:
        with relation_csv.open(encoding="utf-8") as stream:
            ids = [row["relation_id"] for row in csv.DictReader(stream)]
        review(engine, ids, "운영자(원문 대조)", now=NOW)
    return engine


def jpeg_b64():
    buffer = BytesIO()
    Image.new("RGB", (32, 32), (200, 40, 30)).save(buffer, "JPEG")
    return base64.b64encode(buffer.getvalue()).decode()


class FakeSigns:
    def __init__(self, answer):
        self.answer, self.calls = answer, []

    def extract(self, payload, image):
        self.calls.append((payload, image))
        return self.answer


def test_signs_come_only_from_reviewed_relations(app_url):
    prepare(app_url, reviewed=False)
    with connect(app_url) as client:
        fid = farm(client)
        assert client.get(f"/farms/{fid}/symptoms/signs").json() == {"signs": [], "ready": False}
    prepare_review = database_engine(app_url)
    review(prepare_review, ["R_ANT_CLUE_SUNKEN_SPOT"], "운영자(원문 대조)", now=NOW)
    with connect(app_url) as client:
        listed = client.get(f"/farms/{fid}/symptoms/signs").json()
    assert [s["id"] for s in listed["signs"]] == [SPOT]
    assert "움푹 들어간 원형반점" in listed["signs"][0]["quote"]


def test_rule_suggestions_and_assessment_without_saving(app_url):
    prepare(app_url)
    with connect(app_url) as client:
        fid = farm(client)
        base = f"/farms/{fid}/symptoms"
        text = "열매에 약간 움푹 들어간 원형 반점이 생겼어요"
        suggested = client.get(f"{base}/suggest", params={"text": text}).json()
        assert suggested["mode"] == "rules"
        assert [s["clue_id"] for s in suggested["suggestions"]] == [SPOT]
        result = client.get(f"{base}/assess", params={"obs": f"{SPOT}:support"}).json()
        assert client.get(f"{base}/assess", params={"obs": "bad id:x"}).status_code == 422
    assert result["saved"] is None
    assert result["candidates"][0]["label"] == "탄저병"
    assert {c["label"] for c in result["candidates"]} == {"탄저병", "역병"}
    conditions = {(c["candidate"], c["condition"]) for c in result["conditions"]}
    # Conditions of the suspected disease and its look-alikes only; blight shares no sign or part.
    assert ("탄저병", "장마기 비·바람") in conditions
    assert not any(candidate == "역병" for candidate, _ in conditions)
    texts = [step["text"] for step in result["steps"]]
    assert any("건전종자" in text for text in texts)  # official prevention passage
    assert all("약제" not in text or "등록약제" in text for text in texts)
    assert "확진이 아니에요" in result["notice"]
    judged = result["judgment"]
    assert judged["status"] == "suspected" and judged["title"] == "탄저병 의심"
    assert judged["basis"] == ["과실에 약간 움푹 들어간 원형 반점"]
    assert "확진이 아니에요" in judged["note"]
    assert result["weather"]["official_prediction"] is False
    # 0006: look-alikes are diseases sharing a seen-type sign or the affected part (graph), not
    # whichever disease sorts first. Anthracnose (fruit) and blight (root) share neither.
    assert result["lookalikes"] == [] and result["compare"] is None
    assert [c["label"] for c in result["possible"]] == ["탄저병"]


def test_model_suggestions_are_limited_to_the_listed_signs(app_url):
    prepare(app_url)
    with connect(app_url) as client:
        fid = farm(client)
        signs = client.get(f"/farms/{fid}/symptoms/signs").json()["signs"]
        index = [s["id"] for s in signs].index(SPOT)
        fake = FakeSigns({"observations": [{"clue": index, "state": "support",
                                            "why": "과실에 움푹한 둥근 무늬가 보여요"}]})
        client.app.state.symptom_provider = fake
        ask = {"text": "열매에 점, 010-1234-5678", "image_jpeg_b64": jpeg_b64()}
        body = client.post(f"/farms/{fid}/symptoms/suggest", json=ask).json()
        assert body["mode"] == "model" and body["suggestions"][0]["clue_id"] == SPOT
        payload, image = fake.calls[0]
        assert "010-1234-5678" not in payload["description"] and image
        assert [s["label"] for s in payload["signs"]] == [s["label"] for s in signs]
        for bad in ({"observations": [{"clue": 99, "state": "support", "why": "x"}]},
                    {"observations": [{"clue": index, "state": "support", "why": "탄저병입니다"}]},
                    {"unexpected": 1}):
            client.app.state.symptom_provider = FakeSigns(bad)
            fallback = client.post(f"/farms/{fid}/symptoms/suggest",
                                   json={"text": "움푹 들어간 원형 반점"}).json()
            assert fallback["mode"] == "rules"
        not_jpeg = base64.b64encode(b"PNG....").decode()
        assert client.post(f"/farms/{fid}/symptoms/suggest",
                           json={"image_jpeg_b64": not_jpeg}).status_code == 422


def test_saving_keeps_case_observations_record_and_forecast_snapshot(app_url):
    engine = prepare(app_url)
    with connect(app_url) as client:
        fid = farm(client)
        saved = client.post(f"/farms/{fid}/symptoms", json={
            "text": "열매에 움푹한 반점", "keep_record": True,
            "observations": [{"clue_id": SPOT, "state": "support"},
                             {"clue_id": "NOT_A_REVIEWED_SIGN", "state": "support"}],
        })
    assert saved.status_code == 201
    body = saved.json()
    assert body["saved"]["saved_observations"] == 1 and body["saved"]["record_id"]
    with engine.connect() as connection:
        case = connection.execute(select(cases)).mappings().one()
        assert case["farm_id"] == fid and case["status"] == "open"
        assert connection.scalar(select(func.count()).select_from(case_observations)) == 1
        snapshot = connection.execute(select(case_weather_snapshots)).mappings().one()
        assert snapshot["payload"]["official_prediction"] is False
        assert connection.scalar(select(Record.kind)) == "symptom"


def test_permissions_and_ai_limit(app_url):
    prepare(app_url)
    app = create_app(settings(app_url, demo_public_review_enabled=True,
                              demo_visitor_ai_daily_limit=1))
    with TestClient(app) as client:
        admin = login(client)
        shared = client.post("/farms", headers=admin,
                             json={"name": "공용", "planted_on": "2026-04-01"}).json()["id"]
        reviewer = {"Authorization": "Bearer " + client.post("/auth/review").json()["access_token"]}
        visitor = {"Authorization": "Bearer " + client.post(
            "/auth/visit", json={"nickname": "방문", "pin": "1234"}).json()["access_token"]}
        mine = client.post("/farms", headers=visitor,
                           json={"name": "내 밭", "planted_on": "2026-04-01"}).json()["id"]
        save = {"text": "반점", "observations": [{"clue_id": SPOT, "state": "support"}]}
        assert client.get(f"/farms/{shared}/symptoms/assess", headers=reviewer,
                          params={"obs": SPOT}).status_code == 200
        def post(path, who, body):
            return client.post(path, headers=who, json=body).status_code

        assert post(f"/farms/{shared}/symptoms", reviewer, save) == 403
        assert post(f"/farms/{shared}/symptoms", visitor, save) == 403
        assert post(f"/farms/{mine}/symptoms", visitor, save) == 201
        assert post(f"/farms/{mine}/symptoms/suggest", visitor, {"text": "반점"}) == 200
        assert post(f"/farms/{mine}/symptoms/suggest", visitor, {"text": "반점"}) == 429


@pytest.mark.parametrize("obs", ["", f"{SPOT}:counter"])
def test_assessment_holds_without_support(app_url, obs):
    prepare(app_url)
    with connect(app_url) as client:
        fid = farm(client)
        result = client.get(f"/farms/{fid}/symptoms/assess", params={"obs": obs}).json()
    assert result["outcome"] == "held" and result["gate_text"]
    assert result["judgment"]["status"] == "held"


def test_signs_of_both_candidates_hold_the_name(app_url):
    prepare(app_url)
    with connect(app_url) as client:
        fid = farm(client)
        obs = f"{SPOT}:support,CLUE_STEM_BASE_DARK_ROT:support"
        result = client.get(f"/farms/{fid}/symptoms/assess", params={"obs": obs}).json()
    assert result["judgment"]["status"] == "held" and "여러 병" in result["judgment"]["reason"]


def test_held_result_lists_each_disease_to_look_at(app_url):
    # Signs of two diseases: held, and each disease is a 'to look at' row shaped like a
    # suspected judgment (matched / unmatched signs, cause, care), never a judgment.
    prepare(app_url)
    with connect(app_url) as client:
        fid = farm(client)
        obs = f"{SPOT}:support,CLUE_STEM_BASE_DARK_ROT:support"
        held = client.get(f"/farms/{fid}/symptoms/assess", params={"obs": obs}).json()
        judged = client.get(f"/farms/{fid}/symptoms/assess", params={"obs": f"{SPOT}:support"})
        empty = client.get(f"/farms/{fid}/symptoms/assess", params={"obs": ""}).json()
    assert held["judgment"]["status"] == "held"
    views = {v["label"]: v for v in held["to_view"]}
    assert set(views) == {"탄저병", "역병"}
    for view in views.values():
        assert len(view["matched"]) == 1 and len(view["unmatched"]) == 1 and view["seen"] == 2
        assert "살펴볼 후보" in view["title"] and "의심" not in view["title"]
        assert {"cause", "steps", "vectors", "note"} <= set(view)
    assert judged.json()["to_view"] == [] and empty["to_view"] == []
