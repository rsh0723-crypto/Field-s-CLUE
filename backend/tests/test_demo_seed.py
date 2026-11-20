from datetime import UTC, date, datetime
from uuid import uuid4

import pytest
from sqlalchemy import func, insert, select, update
from sqlalchemy.exc import IntegrityError
from test_farm_alerts import add_case
from test_records import connect

from app.database import database_engine
from app.demo.models import demo_seed_rows, non_demo_farm
from app.demo.seed import FARM_ID, TABLES, demo_id, main, remove_demo, seed_demo
from app.models import Farm, Record
from app.weather.farm_alerts import (
    count_evaluable_alerts,
    generate_farm_alerts,
    prioritize_actions,
)


def snapshot(engine):
    with engine.connect() as connection:
        return {
            table.name: connection.scalar(select(func.count()).select_from(table))
            for table in (*TABLES, demo_seed_rows)
        }


def test_repeat_preserves_responses_and_api_contract(app_url):
    engine = database_engine(app_url)
    try:
        assert seed_demo(engine) == 19
        before = snapshot(engine)
        with connect(app_url) as client:
            farms = client.get("/farms")
            assert farms.status_code == 200
            demo = next(f for f in farms.json() if f["id"] == FARM_ID)
            assert demo["name"].startswith("합성 데모")
            response = client.get(f"/farms/{FARM_ID}/records")
            assert response.status_code == 200
            assert len(response.json()) == 2
            record = response.json()[0]
            assert (
                client.patch(
                    f"/farms/{FARM_ID}/records/{record['id']}/status",
                    json={"status": "later", "version": 1},
                ).status_code
                == 200
            )
            assert len(client.get(f"/farms/{FARM_ID}/alerts").json()) == 2
        changed = snapshot(engine)
        assert changed["status_changes"] == before["status_changes"] + 1
        assert seed_demo(engine) == 0
        assert snapshot(engine) == changed
        with engine.connect() as connection:
            status = connection.scalar(select(Record.status).where(Record.id == record["id"]))
            assert status == "later"
    finally:
        engine.dispose()


def test_delete_only_owned_rows_and_recreate(app_url):
    engine = database_engine(app_url)
    other_id = str(uuid4())
    try:
        with engine.begin() as connection:
            connection.execute(
                insert(Farm).values(
                    id=other_id,
                    name="시드 외 시험밭",
                    crop="고추",
                    planted_on=date(2026, 5, 1),
                    repeat_cropping=False,
                )
            )
        before = snapshot(engine)
        assert seed_demo(engine) == 19
        assert remove_demo(engine) == 19
        assert snapshot(engine) == before
        assert remove_demo(engine) == 0
        assert seed_demo(engine) == 19
    finally:
        engine.dispose()


def test_added_record_prevents_partial_deletion(app_url):
    engine = database_engine(app_url)
    try:
        seed_demo(engine)
        with engine.begin() as connection:
            connection.execute(
                insert(Record).values(
                    id=str(uuid4()),
                    farm_id=FARM_ID,
                    recorded_on=date(2026, 8, 1),
                    kind="other",
                    notes="시드 생성 후 추가된 기록",
                    status="unknown",
                    version=1,
                )
            )
        before = snapshot(engine)
        with pytest.raises(IntegrityError):
            remove_demo(engine)
        assert snapshot(engine) == before
    finally:
        engine.dispose()


def test_demo_confirmation_is_not_evidence(app_url):
    engine = database_engine(app_url)
    now = datetime(2026, 11, 20, 3, tzinfo=UTC)
    actions = ["ACTION_SYN_OTHER", "ACTION_SYN_DEMO"]
    try:
        seed_demo(engine)
        # Even later external-grade records on the demo farm remain synthetic.
        add_case(engine, FARM_ID, "ACTION_SYN_DEMO", grade="lab", season="SYN_2025")
        assert generate_farm_alerts(engine, FARM_ID, now) == 0
        with engine.connect() as connection:
            assert count_evaluable_alerts(connection, FARM_ID) == 0
            assert prioritize_actions(connection, FARM_ID, "SYN_2025", actions) == actions
            assert (
                connection.scalar(
                    select(Farm.id).where(
                        Farm.id == FARM_ID,
                        non_demo_farm(Farm.id),
                    )
                )
                is None
            )
        # Existing non-demo filtering is covered in test_farm_alerts.py.
    finally:
        engine.dispose()


def test_collision_does_not_claim_existing_rows(app_url):
    engine = database_engine(app_url)
    try:
        with engine.begin() as connection:
            connection.execute(
                insert(Farm).values(
                    id=FARM_ID,
                    name="기존 데이터",
                    crop="고추",
                    planted_on=date(2026, 5, 1),
                    repeat_cropping=False,
                )
            )
        before = snapshot(engine)
        with pytest.raises(ValueError, match="충돌"):
            seed_demo(engine)
        assert snapshot(engine) == before
        assert remove_demo(engine) == 0
    finally:
        engine.dispose()


def test_registry_tampering_refuses_delete(app_url):
    engine = database_engine(app_url)
    try:
        seed_demo(engine)
        with engine.begin() as connection:
            connection.execute(
                update(demo_seed_rows)
                .where(
                    demo_seed_rows.c.table_name == "farms",
                )
                .values(primary_key={"id": demo_id("unowned")})
            )
        before = snapshot(engine)
        with pytest.raises(ValueError, match="등록 정보"):
            remove_demo(engine)
        assert snapshot(engine) == before
    finally:
        engine.dispose()


def test_cli_is_explicit_and_redacts_database_errors(app_url, capsys, monkeypatch, tmp_path):
    assert main(["create"]) == 0
    assert '"synthetic": true' in capsys.readouterr().out
    assert main(["delete"]) == 0
    capsys.readouterr()
    # No migration is silently applied to an unprepared database.
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'private-db.sqlite3'}")
    assert main(["create"]) == 1
    error = capsys.readouterr().err
    assert "마이그레이션" in error
    assert "private-db" not in error
