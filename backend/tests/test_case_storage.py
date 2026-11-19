from datetime import UTC, date, datetime

import pytest
from sqlalchemy import insert, select
from sqlalchemy.exc import IntegrityError

from app.cases.models import case_action_changes, case_candidates, case_confirmations, cases
from app.cases.storage import (
    ActionVersionConflict,
    change_action_status,
    create_action,
    record_confirmation,
    record_system_candidate,
)
from app.database import database_engine
from app.models import Farm

FARM_ID = "FARM_SYN_1"
CASE_ID = "CASE_SYN_1"
CANDIDATE_ID = "CAND_SYN_1"
ACTION_ID = "ACTION_SYN_1"
NOW = datetime(2026, 1, 1, tzinfo=UTC)


@pytest.fixture
def engine(app_url):
    db = database_engine(app_url)
    with db.begin() as connection:
        connection.execute(
            insert(Farm.__table__).values(
                id=FARM_ID,
                name="Synthetic farm",
                crop="pepper",
                planted_on=date(2025, 5, 1),
                repeat_cropping=False,
            )
        )
        connection.execute(
            insert(cases).values(
                id=CASE_ID,
                farm_id=FARM_ID,
                season="SYN_1",
                status="SYN_OPEN",
                opened_at=NOW,
            )
        )
    yield db
    db.dispose()


def test_system_candidate_never_creates_confirmation(engine):
    with engine.begin() as connection:
        record_system_candidate(
            connection,
            case_id=CASE_ID,
            candidate_id=CANDIDATE_ID,
            rank=1,
            decision="held",
            gate_reason="Synthetic outcome",
        )
    with engine.connect() as connection:
        assert (
            connection.execute(select(case_candidates.c.candidate_id)).scalar_one() == CANDIDATE_ID
        )
        assert connection.execute(select(case_confirmations)).first() is None

    with pytest.raises(IntegrityError), engine.begin() as connection:
        record_confirmation(
            connection,
            case_id=CASE_ID,
            candidate_id=CANDIDATE_ID,
            grade="system",
            confirmed_at=NOW,
            note="Synthetic invalid grade",
        )
    with engine.connect() as connection:
        assert connection.execute(select(case_confirmations)).first() is None


@pytest.mark.parametrize("grade", ["farmer", "extension_center", "lab"])
def test_explicit_confirmation_does_not_require_system_candidate(engine, grade):
    with engine.begin() as connection:
        confirmation_id = record_confirmation(
            connection,
            case_id=CASE_ID,
            candidate_id=CANDIDATE_ID,
            grade=grade,
            confirmed_at=NOW,
            note="Synthetic confirmation",
        )
    with engine.connect() as connection:
        row = connection.execute(select(case_confirmations)).one()
        assert (row.id, row.grade) == (confirmation_id, grade)
        assert connection.execute(select(case_candidates)).first() is None


def test_action_status_versions_conflict_and_keep_history(engine):
    keys = {"case_id": CASE_ID, "action_id": ACTION_ID}
    assert create_action(engine, **keys, status="later") == 1
    assert change_action_status(engine, **keys, status="later", version=1) == 1
    assert change_action_status(engine, **keys, status="done", version=1) == 2
    with pytest.raises(ActionVersionConflict):
        change_action_status(engine, **keys, status="unsure", version=1)
    with engine.connect() as connection:
        history = connection.execute(
            select(case_action_changes.c.version, case_action_changes.c.status).order_by(
                case_action_changes.c.version
            )
        ).all()
    assert history == [(1, "later"), (2, "done")]
