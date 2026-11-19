import json
from datetime import UTC, datetime
from io import BytesIO
from uuid import uuid4

import pytest
from sqlalchemy import func, insert, select
from test_checklists import farm
from test_records import connect

from app.agent import provider
from app.agent.provider import FakeProvider, OpenAIProvider, ProviderError
from app.agent.schemas import TOOL_SCHEMAS, ModelSelection
from app.cases.models import (
    case_actions,
    case_candidates,
    case_confirmations,
    case_observations,
    cases,
)
from app.config import Settings
from app.database import database_engine
from app.knowledge.models import action_display_policies, entities, passages, relations, sources

NOW = datetime(2026, 1, 1, tzinfo=UTC)
CROP = "CROP_SYN_1"
CANDIDATE = "CAND_SYN_1"
CLUE = "CLUE_SYN_1"
ACTION = "ACTION_SYN_1"
GOOD = {"focus": "observation", "action_indices": [0], "observation_index": 0}


@pytest.fixture
def assistant(app_url):
    engine = database_engine(app_url)
    with connect(app_url) as client:
        farm_id = farm(client, "Synthetic farm private marker")
        other_farm = farm(client, "Synthetic other farm")
        case_id = str(uuid4())
        with engine.begin() as connection:
            connection.execute(
                insert(cases).values(
                    id=case_id,
                    farm_id=farm_id,
                    status="SYN_OPEN",
                    season="SYN_1",
                    opened_at=NOW,
                )
            )
            connection.execute(
                insert(entities),
                [
                    {"id": key, "kind": kind, "label": label, "description": "", "version": 1}
                    for key, kind, label in (
                        (CROP, "crop", "고추"),
                        (CANDIDATE, "candidate", "Synthetic candidate"),
                        (CLUE, "clue", "Synthetic clue"),
                        (ACTION, "action", "Synthetic approved action"),
                    )
                ],
            )
            connection.execute(
                insert(sources).values(
                    id="SOURCE_SYN_1",
                    title="Synthetic source",
                    url="https://example.invalid/source",
                    publisher="Synthetic",
                    license="Fixture",
                    collected_at=NOW,
                )
            )
            connection.execute(
                insert(passages).values(
                    id="PASSAGE_SYN_1",
                    source_id="SOURCE_SYN_1",
                    ordinal=1,
                    text="Synthetic evidence private marker",
                    locator="1",
                )
            )
            connection.execute(
                insert(relations),
                [
                    {
                        "id": f"REL_SYN_{index}",
                        "subject_id": CANDIDATE,
                        "relation": relation,
                        "object_id": obj,
                        "polarity": polarity,
                        "scope_crop_id": CROP,
                        "passage_id": "PASSAGE_SYN_1",
                        "review_status": "reviewed",
                        "reviewed_by": "Synthetic",
                        "reviewed_at": NOW,
                        "version": 1,
                    }
                    for index, (relation, obj, polarity) in enumerate(
                        (
                            ("applies_to", CROP, None),
                            ("has_clue", CLUE, "support"),
                            ("treated_by", ACTION, None),
                        )
                    )
                ],
            )
            connection.execute(
                insert(action_display_policies).values(
                    action_id=ACTION,
                    entity_version=1,
                    kind="general",
                )
            )
            connection.execute(
                insert(case_observations).values(
                    case_id=case_id,
                    clue_id=CLUE,
                    state="support",
                    source="farmer",
                )
            )
        yield client, engine, f"/farms/{farm_id}/cases/{case_id}/assistant", other_farm
    engine.dispose()


def test_preview_minimizes_provider_input_and_confirmation_is_idempotent(assistant):
    client, engine, base, other_farm = assistant

    def answer(packet):
        assert packet == {
            "held": False,
            "candidate_count": 1,
            "action_count": 1,
            "rain_event_count": 0,
            "observation_states": ["counter"],
        }
        return GOOD

    client.app.state.agent_provider = FakeProvider(answer)
    response = client.post(
        base + "/preview",
        json={
            "observations": [{"clue_id": CLUE, "state": "counter"}],
        },
    )
    assert response.status_code == 200
    data = response.json()
    assert data["mode"] == "model" and data["focused_action_ids"] == [ACTION]
    assert data["rule"]["outcome"] == "shown" and data["actions"][0]["action_id"] == ACTION
    assert data["source_references"] == [
        {"id": "PASSAGE_SYN_1", "locator": "1", "url": "https://example.invalid/source"},
    ]
    assert data["draft"]["state"] == "counter"
    token = data["draft"]["token"]
    with engine.connect() as connection:
        assert connection.scalar(select(func.count()).select_from(case_observations)) == 1

    assert (
        client.post(base + "/confirm", json={"draft_token": token, "confirmed": False}).status_code
        == 422
    )
    forged = token[:-1] + ("0" if token[-1] != "0" else "1")
    assert (
        client.post(base + "/confirm", json={"draft_token": forged, "confirmed": True}).status_code
        == 422
    )
    other = f"/farms/{other_farm}/cases/" + base.split("/cases/", 1)[1]
    body = {"draft_token": token, "confirmed": True}
    assert client.post(other + "/confirm", json=body).status_code == 404
    confirmed = client.post(base + "/confirm", json=body)
    assert confirmed.status_code == 200 and confirmed.json()["version"] == 2
    assert client.post(base + "/confirm", json=body).json() == confirmed.json()
    with engine.connect() as connection:
        assert connection.scalar(select(func.count()).select_from(case_observations)) == 2
        for table in (case_actions, case_candidates, case_confirmations):
            assert connection.execute(select(table)).first() is None


@pytest.mark.parametrize(
    "bad",
    [
        GOOD | {"medicine": "PRODUCT_SYN_UNLISTED"},
        GOOD | {"focus": "후보가 확정되었습니다."},
        GOOD | {"coordinates": [1.234567, 2.345678]},
        GOOD | {"action_indices": [99]},
        GOOD | {"observation_index": "0"},
    ],
)
def test_invalid_model_output_falls_back_without_exposing_it(assistant, bad):
    client, _, base, _ = assistant
    client.app.state.agent_provider = FakeProvider(lambda packet: bad)
    result = client.post(
        base + "/preview",
        json={
            "observations": [{"clue_id": CLUE, "state": "counter"}],
        },
    )
    assert result.status_code == 200 and result.json()["mode"] == "template"
    assert [item["action_id"] for item in result.json()["actions"]] == [ACTION]
    assert all(
        fragment not in result.text
        for fragment in (
            "PRODUCT_SYN_UNLISTED",
            "확정되었습니다",
            "1.234567",
            "2.345678",
        )
    )


def test_private_request_is_rejected_before_provider_call(assistant, caplog):
    client, _, base, _ = assistant

    def unexpected(packet):
        pytest.fail("provider must not receive private input")

    client.app.state.agent_provider = FakeProvider(unexpected)
    response = client.post(
        base + "/preview",
        json={
            "name": "Synthetic private marker",
            "latitude": 1.234567,
        },
    )
    assert response.status_code == 422
    assert "private marker" not in response.text and "1.234567" not in response.text
    assert "private marker" not in caplog.text and "1.234567" not in caplog.text


def test_provider_failure_preserves_rule_and_returns_template(assistant):
    client, _, base, _ = assistant
    client.app.state.agent_provider = None
    baseline = client.post(base + "/preview", json={}).json()

    def unavailable(packet):
        raise ProviderError("Synthetic provider failure")

    client.app.state.agent_provider = FakeProvider(unavailable)
    result = client.post(base + "/preview", json={}).json()
    assert result == baseline and result["mode"] == "template"


def test_openai_transport_uses_bounded_structured_response(monkeypatch):
    assert len(TOOL_SCHEMAS) == 7
    result = {
        "status": "completed",
        "output": [
            {"type": "message", "content": [{"type": "output_text", "text": json.dumps(GOOD)}]}
        ],
    }

    class FakeOpener:
        def open(self, request, timeout):
            body = json.loads(request.data)
            assert request.full_url == provider.RESPONSES_URL and timeout == 12
            assert body["store"] is False and body["text"]["format"]["strict"] is True
            return BytesIO(json.dumps(result).encode())

    monkeypatch.setattr(provider, "build_opener", lambda handler: FakeOpener())
    packet = {
        "held": False,
        "candidate_count": 1,
        "action_count": 1,
        "rain_event_count": 0,
        "observation_states": ["support"],
    }
    adapter = OpenAIProvider("synthetic", "MODEL_SYN_1")
    assert adapter.select(packet) == GOOD
    result["status"] = "incomplete"
    with pytest.raises(ProviderError):
        adapter.select(packet)


@pytest.mark.live
def test_configured_openai_provider_smoke():
    settings = Settings()
    key, model = settings.openai_api_key.get_secret_value().strip(), settings.openai_model.strip()
    if not key or not model:
        pytest.skip("requires explicit local OpenAI settings")
    result = OpenAIProvider(key, model).select(
        {
            "held": True,
            "candidate_count": 0,
            "action_count": 0,
            "rain_event_count": 0,
            "observation_states": [],
        }
    )
    selection = ModelSelection.model_validate(result)
    assert selection.action_indices == [] and selection.observation_index is None
