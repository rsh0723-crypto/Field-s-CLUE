from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import insert, select
from test_checklists import farm
from test_records import connect

from app.cases.models import cases
from app.cases.storage import create_action, record_confirmation, record_system_candidate
from app.database import database_engine
from app.weather.farm_alerts import count_evaluable_alerts, generate_farm_alerts
from app.weather.models import alerts

PREVIOUS_SEASON = "SEASON_SYN_A"
OTHER_SEASON = "SEASON_SYN_B"
CANDIDATE = "CAND_SYN_1"


def add_case(engine, farm_id, action_id, grade=None, season=PREVIOUS_SEASON):
    case_id = str(uuid4())
    observed = datetime(2025, 1, 1, tzinfo=UTC)
    with engine.begin() as connection:
        connection.execute(
            insert(cases).values(
                id=case_id,
                farm_id=farm_id,
                season=season,
                status="SYN_OPEN",
                opened_at=observed,
            )
        )
        if grade is None:
            record_system_candidate(
                connection,
                case_id=case_id,
                candidate_id=CANDIDATE,
                rank=1,
                decision="held",
                gate_reason="SYN_REASON",
            )
        else:
            confirm(connection, case_id, grade)
    create_action(engine, case_id=case_id, action_id=action_id, status="done")
    return case_id


def confirm(connection, case_id, grade):
    record_confirmation(
        connection,
        case_id=case_id,
        candidate_id=CANDIDATE,
        grade=grade,
        confirmed_at=datetime(2025, 1, 1, tzinfo=UTC),
        note="SYN_NOTE",
    )


def moment(value):
    return datetime.fromisoformat(value + "+09:00")


def test_next_season_uses_explicit_action_ids_and_external_confirmation_only(app_url):
    engine = database_engine(app_url)
    try:
        with connect(app_url) as client:
            farm_id = farm(client)
            unrelated = farm(client, name="다른 합성밭")
            base = f"/farms/{farm_id}/alerts"
            baseline = [f"ACTION_SYN_{number}" for number in range(1, 7)]
            request = {"previous_season": PREVIOUS_SEASON, "action_ids": baseline}
            add_case(engine, farm_id, baseline[0], grade="farmer")
            add_case(engine, farm_id, baseline[1])
            add_case(engine, unrelated, baseline[2], grade="lab")
            add_case(engine, farm_id, baseline[3], grade="lab", season=OTHER_SEASON)
            response = client.post(f"{base}/next-season-priority", json=request)
            assert response.status_code == 200
            assert response.json() == {"action_ids": baseline}

            add_case(engine, farm_id, baseline[5], grade="extension_center")
            add_case(engine, farm_id, baseline[4], grade="lab")
            add_case(engine, farm_id, "ACTION_SYN_UNLISTED", grade="lab")
            response = client.post(f"{base}/next-season-priority", json=request)
            assert response.json() == {"action_ids": baseline[4:] + baseline[:4]}
    finally:
        engine.dispose()


def test_opt_in_quiet_hours_and_evaluation_exclusion(app_url):
    engine = database_engine(app_url)
    try:
        with connect(app_url) as client:
            farm_id = farm(client)
            base = f"/farms/{farm_id}/alerts"
            farm_case = add_case(engine, farm_id, "ACTION_SYN_1", grade="farmer")
            add_case(engine, farm_id, "ACTION_SYN_2")
            night = moment("2026-11-11T21:00:00")
            morning = moment("2026-11-12T06:00:00")

            assert client.get(f"{base}/settings").json() == {
                "own_record_alerts": False,
                "version": 0,
            }
            assert generate_farm_alerts(engine, farm_id, night) == 0
            with engine.connect() as connection:
                assert connection.execute(select(alerts)).first() is None

            enable = {"own_record_alerts": True, "version": 0}
            assert client.patch(f"{base}/settings", json=enable).json() == {
                "own_record_alerts": True,
                "version": 1,
            }
            assert client.patch(f"{base}/settings", json=enable).status_code == 409
            assert generate_farm_alerts(engine, farm_id, night) == 0
            assert client.get(base).json() == []
            assert (
                client.patch(
                    f"{base}/settings",
                    json={
                        "own_record_alerts": False,
                        "version": 1,
                    },
                ).status_code
                == 200
            )
            assert generate_farm_alerts(engine, farm_id, morning) == 0
            assert client.get(base).json() == []

            assert (
                client.patch(
                    f"{base}/settings",
                    json={
                        "own_record_alerts": True,
                        "version": 2,
                    },
                ).status_code
                == 200
            )
            assert generate_farm_alerts(engine, farm_id, morning) == 1
            assert generate_farm_alerts(engine, farm_id, morning) == 0
            [item] = client.get(base).json()
            assert (item["type"], item["basis"], item["event_id"]) == ("farm", "own_record", None)
            assert not item["official_prediction"]
            assert item["payload"]["title"] == "내 기록 기반"
            assert item["payload"]["case_id"] == farm_case
            assert "SYN_NOTE" not in str(item)
            with engine.connect() as connection:
                assert count_evaluable_alerts(connection, farm_id) == 0

            with engine.begin() as connection:
                confirm(connection, farm_case, "lab")
            assert generate_farm_alerts(engine, farm_id, morning) == 0
            assert client.get(base).json() == [item]

            case_id = add_case(engine, farm_id, "ACTION_SYN_3", grade="farmer")
            with engine.begin() as connection:
                confirm(connection, case_id, "extension_center")
            assert generate_farm_alerts(engine, farm_id, morning) == 1
            by_case = {
                item["payload"]["case_id"]: item["basis"] for item in client.get(base).json()
            }
            assert by_case == {farm_case: "own_record", case_id: "confirmed_case"}
            with engine.connect() as connection:
                assert count_evaluable_alerts(connection, farm_id) == 1
    finally:
        engine.dispose()


def test_pending_own_record_yields_to_external_confirmation(app_url):
    engine = database_engine(app_url)
    try:
        with connect(app_url) as client:
            farm_id = farm(client)
            base = f"/farms/{farm_id}/alerts"
            case_id = add_case(engine, farm_id, "ACTION_SYN_1", grade="farmer")
            assert (
                client.patch(
                    f"{base}/settings",
                    json={
                        "own_record_alerts": True,
                        "version": 0,
                    },
                ).status_code
                == 200
            )
            assert generate_farm_alerts(engine, farm_id, moment("2026-11-11T21:00:00")) == 0
            assert (
                client.patch(
                    f"{base}/settings",
                    json={
                        "own_record_alerts": False,
                        "version": 1,
                    },
                ).status_code
                == 200
            )
            with engine.begin() as connection:
                confirm(connection, case_id, "lab")
            assert generate_farm_alerts(engine, farm_id, moment("2026-11-12T06:00:00")) == 1
            [item] = client.get(base).json()
            assert item["basis"] == "confirmed_case"
            with engine.connect() as connection:
                assert count_evaluable_alerts(connection, farm_id) == 1
    finally:
        engine.dispose()
