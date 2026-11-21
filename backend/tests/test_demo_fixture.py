import json
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, insert, select, update
from test_checklists import farm
from test_checklists import sources as checklist_sources
from test_demo_access import settings
from test_records import connect
from test_soil import body as soil_body

from app.agent import tools
from app.cases.models import case_confirmations, case_observations, cases
from app.database import database_engine
from app.demo_fixture import (
    ACTION,
    CANDIDATE,
    CLUE,
    CROP,
    FARM_ID,
    FixtureError,
    create_fixture,
    delete_fixture,
    identifier,
    main,
    verify,
)
from app.demo_registry import seed_rows
from app.knowledge.actions import get_reviewed_actions
from app.knowledge.models import action_display_policies, relations
from app.main import create_app
from app.models import Base, Farm, Record
from app.weather.farm_alerts import (
    count_evaluable_alerts,
    generate_farm_alerts,
    prioritize_actions,
)
from app.weather.models import alerts

NOW = datetime(2026, 11, 21, 3, tzinfo=UTC)


def test_fixture_requires_session_and_public_reviewer_cannot_write(app_url):
    with TestClient(create_app(settings(app_url, demo_public_review_enabled=True))) as client:
        create_fixture(client.app.state.engine, now=NOW)
        assert client.get("/demo/fixture").status_code == 401
        token = client.post("/auth/review").json()["access_token"]
        headers = {"Authorization": "Bearer " + token}
        assert client.get("/demo/fixture", headers=headers).json()["farm_id"] == FARM_ID
        assert client.post("/demo/fixture", headers=headers, json={}).status_code == 403
        assert client.post(f"/farms/{FARM_ID}/records", headers=headers,
                           json={}).status_code == 403


def counts(engine):
    with engine.connect() as connection:
        return {
            table.name: connection.scalar(select(func.count()).select_from(table))
            for table in Base.metadata.sorted_tables
            if table.name != "demo_seed_rows"
        }


@pytest.fixture
def prepared(app_url):
    engine = database_engine(app_url)
    with connect(app_url) as client:
        fid = farm(client, "기존 사용자 합성 밭")
        original = client.post(f"/farms/{fid}/checklists/import", json=checklist_sources()).json()
        item = original["items"][0]
        assert (
            client.patch(
                f"/farms/{fid}/checklists/tasks/{item['id']}/status",
                json={
                    "status": "done",
                    "version": 1,
                },
            ).status_code
            == 200
        )
        assert client.post(f"/farms/{fid}/soil/import", json=soil_body()).status_code == 200
        try:
            yield engine, client, fid
        finally:
            engine.dispose()


def test_seed_repeat_and_delete_preserve_all_existing_data(prepared):
    engine, client, source = prepared
    before = counts(engine)
    original = client.get(f"/farms/{source}/checklists/latest").json()
    assert client.get("/demo/fixture").json() is None
    first = create_fixture(engine, source, NOW)
    assert first["result"] == "created" and first["missing_rows"] == first["modified_rows"] == 0
    after = counts(engine)
    second = create_fixture(engine, source, NOW)
    assert second["result"] == "already_exists"
    assert counts(engine) == after
    assert client.get(f"/farms/{source}/checklists/latest").json() == original
    copied = client.get(f"/farms/{FARM_ID}/checklists/latest").json()
    assert copied["items"][0]["status"] == "pending"  # Evidence only, never old responses.
    assert copied["items"][0]["evidence"] == original["items"][0]["evidence"]
    assert copied["forecast"]["issued_at_kst"] == original["forecast"]["issued_at_kst"]
    assert client.get(f"/farms/{FARM_ID}/soil").json()["drainage"]["total_ha"] == "38"
    snapshot = client.get("/demo/fixture").json()
    assert snapshot["synthetic"] is True and snapshot["farm_id"] == FARM_ID
    assert [case["season"] for case in snapshot["cases"]] == ["2025", "2026"]
    assert len(snapshot["cases"][0]["confirmations"]) == 1
    assert len(snapshot["cases"][1]["confirmations"]) == 0
    assert "합성" in snapshot["warning"]
    assert "실제" in snapshot["cases"][0]["confirmations"][0]["note"]
    assert "latitude" not in json.dumps(snapshot)
    assert delete_fixture(engine)["result"] == "deleted"
    assert counts(engine) == before
    assert client.get("/demo/fixture").json() is None


def test_seed_without_reference_does_not_invent_weather_soil_or_coordinates(prepared):
    engine, client, _ = prepared
    create_fixture(engine, now=NOW)
    assert client.get(f"/farms/{FARM_ID}/checklists/latest").json() is None
    assert client.get(f"/farms/{FARM_ID}/soil").json() is None
    assert client.get(f"/farms/{FARM_ID}/location").json() is None
    assert len(client.get(f"/farms/{FARM_ID}/records").json()) == 2


def test_invalid_reference_rolls_back_entire_seed(prepared):
    engine, _, _ = prepared
    before = counts(engine)
    with pytest.raises(FixtureError):
        create_fixture(engine, str(uuid4()), NOW)
    assert counts(engine) == before
    with engine.connect() as connection:
        assert connection.scalar(select(func.count()).select_from(seed_rows)) == 0


def test_preexisting_deterministic_id_is_never_adopted_or_overwritten(prepared):
    engine, _, _ = prepared
    with engine.begin() as connection:
        connection.execute(
            insert(Farm).values(
                id=FARM_ID,
                name="기존 행 보존",
                crop="고추",
                planted_on=NOW.date(),
                repeat_cropping=False,
            )
        )
    before = counts(engine)
    with pytest.raises(FixtureError, match="충돌"):
        create_fixture(engine, now=NOW)
    assert counts(engine) == before


def test_recreate_preserves_edits_and_delete_refuses_modified_owned_rows(prepared):
    engine, client, _ = prepared
    create_fixture(engine, now=NOW)
    record = client.get(f"/farms/{FARM_ID}/records").json()[0]
    assert (
        client.patch(
            f"/farms/{FARM_ID}/records/{record['id']}/status",
            json={
                "status": "done",
                "version": 1,
            },
        ).status_code
        == 200
    )
    repeated = create_fixture(engine, now=NOW)
    assert repeated["modified_rows"] > 0
    before = counts(engine)
    with pytest.raises(FixtureError, match="변경"):
        delete_fixture(engine)
    assert counts(engine) == before


def test_user_rows_attached_to_demo_are_not_deleted_and_transaction_rolls_back(prepared):
    engine, client, _ = prepared
    create_fixture(engine, now=NOW)
    record = client.post(
        f"/farms/{FARM_ID}/records",
        json={
            "recorded_on": "2026-11-21",
            "kind": "other",
            "notes": "추가 사용자 행 보존",
        },
    ).json()
    before = counts(engine)
    with pytest.raises(FixtureError, match="추가 사용자"):
        delete_fixture(engine)
    assert counts(engine) == before
    with engine.connect() as connection:
        assert connection.scalar(select(Record.id).where(Record.id == record["id"]))
        assert verify(connection)["missing_rows"] == 0


def test_non_foreign_key_references_block_deletion(prepared):
    engine, _, source = prepared
    create_fixture(engine, now=NOW)
    with engine.begin() as connection:
        case_id = str(uuid4())
        connection.execute(
            insert(cases).values(
                id=case_id,
                farm_id=source,
                season="2026",
                opened_at=NOW,
                status="open",
            )
        )
        connection.execute(
            insert(case_observations).values(
                id=str(uuid4()),
                case_id=case_id,
                clue_id=CLUE,
                state="unknown",
                source="farmer",
            )
        )
    before = counts(engine)
    with pytest.raises(FixtureError, match="참조"):
        delete_fixture(engine)
    assert counts(engine) == before


def test_synthetic_confirmation_knowledge_and_alerts_are_excluded_even_if_promoted(prepared):
    engine, _, _ = prepared
    create_fixture(engine, now=NOW)
    with engine.begin() as connection:
        connection.execute(
            update(relations)
            .values(
                review_status="reviewed",
                reviewed_by="합성 테스트",
                reviewed_at=NOW,
            )
            .where(relations.c.subject_id == CANDIDATE)
        )
        connection.execute(
            insert(action_display_policies).values(
                action_id=ACTION,
                entity_version=1,
                kind="general",
            )
        )
        connection.execute(
            update(alerts)
            .where(alerts.c.farm_id == FARM_ID)
            .values(
                basis="confirmed_case",
            )
        )
        assert prioritize_actions(connection, FARM_ID, "2025", ["OTHER", ACTION]) == [
            "OTHER",
            ACTION,
        ]
        assert count_evaluable_alerts(connection, FARM_ID) == 0
        assert get_reviewed_actions(connection, CANDIDATE).actions == ()
        assert tools.crop_scope(connection, "합성 작물 범위 예시") is None
        assert tools.reviewed_clue_ids(connection, CROP) == set()
        assert tools.search_sources(connection, "", CROP, CANDIDATE) == []
        assert tools.rank_candidates(connection, identifier("case-2025"), CROP).outcome == "held"
        assert connection.scalar(select(func.count()).select_from(case_confirmations)) == 1
    assert generate_farm_alerts(engine, FARM_ID, NOW) == 0


def test_cli_check_create_delete_and_no_network(prepared, monkeypatch, capsys):
    engine, _, _ = prepared
    import urllib.request

    def unexpected(*args, **kwargs):
        pytest.fail("The fixture must not call any network provider")

    monkeypatch.setattr(urllib.request.OpenerDirector, "open", unexpected)
    assert main(["check"]) == 0
    assert json.loads(capsys.readouterr().out)["owned_rows"] == 0
    assert main(["create"]) == 0
    assert json.loads(capsys.readouterr().out)["result"] == "created"
    assert main(["create"]) == 0
    assert json.loads(capsys.readouterr().out)["result"] == "already_exists"
    assert main(["delete"]) == 0
    assert json.loads(capsys.readouterr().out)["result"] == "deleted"
