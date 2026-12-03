"""Free questions with synthetic passages and a fake model provider; no external calls."""

from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import insert
from test_checklists import farm
from test_demo_access import login, settings
from test_official_passages import manifest
from test_records import connect

from app.agent.ask import (
    DIAGNOSIS_ANSWER,
    NOT_FOUND,
    PESTICIDE_ANSWER,
    redact,
    rule_route,
    validate_explanation,
)
from app.agent.provider import ProviderError
from app.database import database_engine
from app.knowledge.models import entities, relations
from app.knowledge.official_passages import load
from app.knowledge.scopes import BUILT_IN, enabled_crops, find_scope
from app.main import create_app

NOW = datetime(2026, 11, 21, 3, tzinfo=UTC)
PEPPER = BUILT_IN[0]


class FakeAsk:
    def __init__(self, route=None, explain=None):
        self._route, self._explain = route, explain
        self.payloads = []

    def route(self, payload):
        self.payloads.append(("route", payload))
        if isinstance(self._route, Exception):
            raise self._route
        return self._route

    def explain(self, payload):
        self.payloads.append(("explain", payload))
        if isinstance(self._explain, Exception):
            raise self._explain
        return self._explain


@pytest.fixture
def ready(app_url):
    load(database_engine(app_url), manifest(), now=NOW)
    with connect(app_url) as client:
        yield client, farm(client, "합성 질문 밭")


def ask(client, fid, question):
    response = client.get(f"/farms/{fid}/ask", params={"q": question})
    assert response.status_code == 200, response.text
    return response.json()


def test_scope_registry_enables_only_pepper_anthracnose():
    assert enabled_crops() == ("고추",)
    assert find_scope("고추", "탄저병") == PEPPER
    assert find_scope("토마토", "역병") is None


def test_rule_routing_answers_with_cited_official_text(ready):
    client, fid = ready
    body = ask(client, fid, "과실 표면은 어떻게 변하나요?")
    assert body["mode"] == "rules" and body["status"] == "answered"
    assert body["intent"] == "disease_info"
    assert body["tools"] == ["official_passages", "knowledge_graph"]
    assert body["evidence"][0]["kind"] == "official_passage"
    assert body["evidence"][0]["reviewed"] is False
    assert body["answer"][0]["text"] == "합성 과실 표면 관찰 문단"
    assert all(cite < len(body["evidence"]) for item in body["answer"] for cite in item["cites"])
    assert body["scope"] == {"crop": "고추", "topic": ""}  # no disease named in the question


def test_korean_endings_still_find_passages(ready):
    client, fid = ready
    # "잔재물을" carries a particle; the stem "잔재" still matches the passage.
    body = ask(client, fid, "잔재물을 어떻게 해야 하나요")
    assert body["status"] == "answered"
    assert "잔재물" in body["evidence"][0]["text"]


def test_missing_evidence_is_reported_not_invented(app_url):
    with connect(app_url) as client:
        fid = farm(client)
        body = ask(client, fid, "탄저병은 어떤 조건에서 퍼지나요")
    assert body["status"] == "not_found" and body["evidence"] == []
    assert body["answer"] == [{"text": NOT_FOUND, "cites": []}]


@pytest.mark.parametrize("question", [
    "탄저병에 무슨 약 뿌려야 해요?", "농약 몇 배로 희석해요?", "살포 간격은 며칠이에요",
])
def test_pesticide_questions_get_the_fixed_answer(ready, question):
    client, fid = ready
    body = ask(client, fid, question)
    assert body["status"] == "guarded" and body["intent"] == "pesticide_request"
    assert body["answer"] == [{"text": PESTICIDE_ANSWER, "cites": []}]
    assert body["evidence"] == []
    assert body["pesticide_lookup_url"].startswith("https://psis.rda.go.kr/")


def test_diagnosis_questions_do_not_confirm_a_disease(ready):
    client, fid = ready
    body = ask(client, fid, "우리 밭 과실이 탄저병 맞나요?")
    assert body["status"] == "guarded" and body["intent"] == "diagnosis_request"
    assert body["answer"] == [{"text": DIAGNOSIS_ANSWER, "cites": []}]


def test_other_crops_are_out_of_scope(ready):
    client, fid = ready
    body = ask(client, fid, "토마토 잎에 반점이 생기면?")
    assert body["status"] == "out_of_scope" and "고추 병" in body["answer"][0]["text"]


def test_model_route_and_cited_explanation(ready):
    client, fid = ready
    fake = FakeAsk(
        {"intent": "disease_info", "tools": ["official_passages"], "search_terms": ["과실"]},
        {"sentences": [{"text": "공식 원문에 합성 과실 표면 관찰 문단이 있어요.", "cites": [0]}]},
    )
    client.app.state.ask_provider = fake
    response = client.post(f"/farms/{fid}/ask",
                           json={"question": "과실 표면이 궁금해요 010-1234-5678"})
    body = response.json()
    assert body["mode"] == "model" and body["status"] == "answered"
    expected = "공식 원문에 합성 과실 표면 관찰 문단이 있어요."
    assert body["answer"] == [{"text": expected, "cites": [0]}]
    route_payload = fake.payloads[0][1]
    assert "010-1234-5678" not in route_payload["question"]
    assert "합성 질문 밭" not in str(fake.payloads)  # farm name never leaves the server
    explain_payload = fake.payloads[1][1]
    assert [item["n"] for item in explain_payload["evidence"]] == list(range(len(body["evidence"])))


@pytest.mark.parametrize("bad", [
    {"sentences": [{"text": "1000배로 희석해 뿌리세요.", "cites": [0]}]},
    {"sentences": [{"text": "이 밭은 탄저병입니다.", "cites": [0]}]},
    {"sentences": [{"text": "근거 없는 문장", "cites": [9]}]},
    {"sentences": [{"text": "인용 없음", "cites": []}]},
    {"unexpected": True},
])
def test_unsafe_or_uncited_model_answers_fall_back_to_quotes(ready, bad):
    client, fid = ready
    client.app.state.ask_provider = FakeAsk(
        {"intent": "disease_info", "tools": ["official_passages"], "search_terms": ["과실"]}, bad
    )
    body = client.post(f"/farms/{fid}/ask", json={"question": "과실 표면은?"}).json()
    assert body["mode"] == "rules" and body["status"] == "answered"
    assert body["answer"][0]["text"] == "합성 과실 표면 관찰 문단"


def test_model_failure_uses_rule_routing(ready):
    client, fid = ready
    client.app.state.ask_provider = FakeAsk(ProviderError("down"), ProviderError("down"))
    body = client.post(f"/farms/{fid}/ask", json={"question": "과실 표면은?"}).json()
    assert body["mode"] == "rules" and body["status"] == "answered"


def test_model_cannot_route_a_pesticide_question_around_the_guard(ready):
    client, fid = ready
    fake = FakeAsk(
        {"intent": "disease_info", "tools": ["official_passages"], "search_terms": ["약"]},
        {"sentences": [{"text": "공식 원문 문장", "cites": [0]}]},
    )
    client.app.state.ask_provider = fake
    body = client.post(f"/farms/{fid}/ask", json={"question": "무슨 농약을 쓰면 돼?"}).json()
    assert body["status"] == "guarded" and body["answer"][0]["text"] == PESTICIDE_ANSWER
    assert [kind for kind, _ in fake.payloads] == ["route"]  # no explanation was requested


def test_records_stay_on_the_server(ready):
    client, fid = ready
    client.post(f"/farms/{fid}/records", json={
        "recorded_on": "2026-11-20", "kind": "symptom", "notes": "합성 메모 비밀", "status": "done",
    })
    fake = FakeAsk(
        {"intent": "records", "tools": ["records"], "search_terms": []},
        {"sentences": [{"text": "최근 기록이 있어요.", "cites": [0]}]},
    )
    client.app.state.ask_provider = fake
    body = client.post(f"/farms/{fid}/ask", json={"question": "최근 작업 기록 알려줘"}).json()
    assert body["evidence"][0]["kind"] == "record"
    assert body["evidence"][0]["notes"] == "합성 메모 비밀"  # shown to the farmer
    assert "합성 메모 비밀" not in str(fake.payloads)  # never sent to the model


def test_reviewed_knowledge_relations_are_used_and_drafts_are_not(ready, app_url):
    client, fid = ready
    engine = database_engine(app_url)
    with engine.begin() as connection:
        for entity_id, kind, label in (
            ("CROP_ASK", "crop", "고추"),
            ("CAND_ASK", "candidate", "합성 후보"),
            ("CLUE_ASK", "clue", "합성 단서"),
        ):
            connection.execute(insert(entities).values(
                id=entity_id, kind=kind, label=label, description="", version=1))
        connection.execute(insert(relations).values(
            id="REL_ASK_DRAFT", subject_id="CAND_ASK", relation="has_clue", object_id="CLUE_ASK",
            polarity="support", scope_crop_id="CROP_ASK", passage_id="SYN-OFFICIAL-1-P001",
            review_status="draft", version=1))
    body = ask(client, fid, "과실 표면 단서는?")
    assert all(item["kind"] != "knowledge" for item in body["evidence"])
    with engine.begin() as connection:
        connection.execute(insert(relations).values(
            id="REL_ASK_OK", subject_id="CAND_ASK", relation="has_clue", object_id="CLUE_ASK",
            polarity="support", scope_crop_id="CROP_ASK", passage_id="SYN-OFFICIAL-1-P001",
            review_status="reviewed", reviewed_by="합성 검토자", reviewed_at=NOW, version=1))
    body = ask(client, fid, "과실 표면 단서는?")
    knowledge = [item for item in body["evidence"] if item["kind"] == "knowledge"]
    assert len(knowledge) == 1 and knowledge[0]["reviewed"] is True
    assert knowledge[0]["text"].startswith("합성 후보 → 합성 단서")


def test_reviewers_use_rules_only_and_model_calls_are_limited(app_url):
    load(database_engine(app_url), manifest(), now=NOW)
    app = create_app(settings(app_url, demo_public_review_enabled=True))
    with TestClient(app) as client:
        admin = login(client)
        fid = client.post("/farms", headers=admin,
                          json={"name": "합성 권한 밭", "planted_on": "2026-04-01"}).json()["id"]
        fake = FakeAsk(
            {"intent": "disease_info", "tools": ["official_passages"], "search_terms": ["과실"]},
            {"sentences": [{"text": "원문 요약", "cites": [0]}]},
        )
        client.app.state.ask_provider = fake
        reviewer = {"Authorization": "Bearer " + client.post("/auth/review").json()["access_token"]}
        assert client.get(f"/farms/{fid}/ask", params={"q": "과실은?"},
                          headers=reviewer).json()["mode"] == "rules"
        assert client.post(f"/farms/{fid}/ask", json={"question": "과실은?"},
                           headers=reviewer).status_code == 403
        assert fake.payloads == []
        codes = [client.post(f"/farms/{fid}/ask", json={"question": "과실은?"},
                             headers=admin).status_code for _ in range(4)]
        assert codes[:3] == [200, 200, 200] and codes[3] == 429


def test_question_length_and_farm_checks(ready):
    client, fid = ready
    assert client.get(f"/farms/{fid}/ask", params={"q": "가" * 301}).status_code == 422
    missing = "00000000-0000-0000-0000-000000000000"
    assert client.get(f"/farms/{missing}/ask", params={"q": "과실은?"}).status_code == 404


def test_helpers():
    assert "[생략]" in redact("연락처 010-1234-5678 좌표 36.56789")
    assert rule_route("비 오면 어떻게 돼?", PEPPER).intent == "weather"
    assert rule_route("예방하려면 어떻게 관리해요?", PEPPER).intent == "prevention"
    evidence = [
        "건전종자를 파종하고, 건전묘를 이식한다.",
        "고추역병은 고추밭이 습해서 발생하는 병이다.",
    ]
    good = {"sentences": [{"text": "건전종자를 파종하고 건전묘를 이식해요.", "cites": [0]}]}
    assert validate_explanation(good, evidence) == [
        {"text": "건전종자를 파종하고 건전묘를 이식해요.", "cites": [0]}
    ]
    assert validate_explanation({"sentences": [{"text": "문장", "cites": [2]}]}, evidence) is None
    # Right content, wrong citation: the sentence paraphrases [0] but cites the blight text [1].
    wrong = {"sentences": [{"text": "건전종자를 파종하고 건전묘를 이식해요.", "cites": [1]}]}
    assert validate_explanation(wrong, evidence) is None


@pytest.mark.parametrize("question, status", [
    ("오늘 점심 뭐 먹지?", "not_found"), ("주식 지금 사도 될까요?", "not_found"),
    ("너 누구야?", "not_found"), ("고추장 맛있게 담그는 법 알려줘", "not_found"),
    ("ㅋㅋㅋㅋ", "not_found"), ("고추 탄저병 내년에 몇 퍼센트 생길지 알려줘", "not_found"),
    # A pepper disease without loaded text: no quoting another disease's passages (0006).
    ("고추에 칼라병 생기면 어떻게 해?", "not_found"),  # a name not in the NCPMS list
    ("고추 꽃에 총채벌레가 많아요", "out_of_scope"),
    ("진딧물이 많아요 어떡해요", "out_of_scope"),
])
def test_unrelated_questions_get_no_grounds_answer(ready, question, status):
    client, fid = ready
    fake = FakeAsk({"intent": "disease_info", "tools": ["official_passages"],
                    "search_terms": ["과실"]},
                   {"sentences": [{"text": "합성 과실 표면 관찰 문단", "cites": [0]}]})
    client.app.state.ask_provider = fake
    body = client.post(f"/farms/{fid}/ask", json={"question": question}).json()
    assert body["status"] == status and body["evidence"] == []
    assert body["answer"][0]["cites"] == []
    assert fake.payloads == []          # decided before any model call


def test_model_saying_no_answer_is_kept(ready):
    client, fid = ready
    client.app.state.ask_provider = FakeAsk(
        {"intent": "disease_info", "tools": ["official_passages"], "search_terms": ["과실"]},
        {"sentences": []})
    body = client.post(f"/farms/{fid}/ask", json={"question": "과실 표면은?"}).json()
    assert body["status"] == "not_found" and body["answer"] == [{"text": NOT_FOUND, "cites": []}]


def test_domain_questions_still_answered(ready):
    client, fid = ready
    assert ask(client, fid, "과실 표면은 어떻게 변하나요?")["status"] == "answered"
    prevention = ask(client, fid, "고추 탄저병 예방은 어떻게 해요?")
    assert prevention["status"] in ("answered", "not_found")
    assert ask(client, fid, "탄저병에 무슨 약 뿌려야 해요?")["status"] == "guarded"


def test_model_cannot_hold_back_a_plain_question_as_diagnosis(ready):
    client, fid = ready
    client.app.state.ask_provider = FakeAsk(
        {"intent": "diagnosis_request", "tools": ["official_passages"], "search_terms": ["과실"]},
        {"sentences": [{"text": "합성 과실 표면 관찰 문단 (증거 0)", "cites": [0]}]})
    question = {"question": "과실 표면은 어떻게 변하나요?"}
    body = client.post(f"/farms/{fid}/ask", json=question).json()
    assert body["status"] == "answered" and body["intent"] != "diagnosis_request"
    assert body["answer"][0]["text"] == "합성 과실 표면 관찰 문단"


def test_model_cannot_route_around_the_diagnosis_guard(ready):
    client, fid = ready
    client.app.state.ask_provider = FakeAsk(
        {"intent": "disease_info", "tools": ["official_passages"], "search_terms": ["과실"]},
        {"sentences": [{"text": "합성 과실 표면 관찰 문단", "cites": [0]}]})
    question = {"question": "우리 밭 과실이 탄저병 맞나요?"}
    body = client.post(f"/farms/{fid}/ask", json=question).json()
    assert body["status"] == "guarded"
    assert body["answer"] == [{"text": DIAGNOSIS_ANSWER, "cites": []}]
