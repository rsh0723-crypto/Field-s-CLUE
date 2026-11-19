from datetime import UTC, datetime
from typing import Literal

from sqlalchemy import Engine, insert, select, update
from sqlalchemy.engine import Connection

from app.cases.models import (
    case_action_changes,
    case_actions,
    case_candidates,
    case_confirmations,
)
from app.models import new_id

ActionStatus = Literal["done", "later", "unsure"]
ConfirmationGrade = Literal["farmer", "extension_center", "lab"]


class ActionVersionConflict(ValueError):
    """The action was changed by another writer."""


def record_system_candidate(
    connection: Connection,
    *,
    case_id: str,
    candidate_id: str,
    rank: int,
    decision: Literal["shown", "held"],
    gate_reason: str | None,
) -> None:
    connection.execute(
        insert(case_candidates).values(
            case_id=case_id,
            candidate_id=candidate_id,
            rank=rank,
            decision=decision,
            gate_reason=gate_reason,
        )
    )


def record_confirmation(
    connection: Connection,
    *,
    case_id: str,
    candidate_id: str,
    grade: ConfirmationGrade,
    confirmed_at: datetime,
    note: str,
) -> str:
    confirmation_id = new_id()
    connection.execute(
        insert(case_confirmations).values(
            id=confirmation_id,
            case_id=case_id,
            candidate_id=candidate_id,
            grade=grade,
            confirmed_at=confirmed_at,
            note=note,
        )
    )
    return confirmation_id


def create_action(engine: Engine, *, case_id: str, action_id: str, status: ActionStatus) -> int:
    keys = {"case_id": case_id, "action_id": action_id}
    with engine.begin() as connection:
        connection.execute(insert(case_actions).values(**keys, status=status, version=1))
        connection.execute(
            insert(case_action_changes).values(
                **keys,
                status=status,
                version=1,
                changed_at=datetime.now(UTC),
            )
        )
    return 1


def change_action_status(
    engine: Engine,
    *,
    case_id: str,
    action_id: str,
    status: ActionStatus,
    version: int,
) -> int:
    keys = {"case_id": case_id, "action_id": action_id}
    identity = (case_actions.c.case_id == case_id, case_actions.c.action_id == action_id)
    with engine.begin() as connection:
        current = connection.execute(select(case_actions).where(*identity)).mappings().one_or_none()
        if current is None:
            raise LookupError("사례에 해당 조치가 없습니다.")
        if current.version != version:
            raise ActionVersionConflict("조치의 버전이 변경되었습니다.")
        if current.status == status:
            return version
        next_version = version + 1
        result = connection.execute(
            update(case_actions)
            .where(*identity, case_actions.c.version == version)
            .values(status=status, version=next_version)
        )
        if result.rowcount != 1:
            raise ActionVersionConflict("조치의 버전이 변경되었습니다.")
        connection.execute(
            insert(case_action_changes).values(
                **keys,
                status=status,
                version=next_version,
                changed_at=datetime.now(UTC),
            )
        )
        return next_version
