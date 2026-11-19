from base64 import urlsafe_b64decode, urlsafe_b64encode
from hmac import compare_digest, digest
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.agent.schemas import ObservationInput
from app.cases.models import case_observations


class Draft(ObservationInput):
    id: UUID
    case_id: UUID


def sign_draft(draft: Draft, key: bytes) -> str:
    data = urlsafe_b64encode(draft.model_dump_json().encode()).rstrip(b"=")
    return f"{data.decode()}.{digest(key, data, 'sha256').hex()}"


def read_draft(token: str, key: bytes) -> Draft:
    encoded, signature = token.split(".", 1)
    data = encoded.encode("ascii")
    if not compare_digest(digest(key, data, "sha256").hex(), signature):
        raise ValueError("unverified draft")
    return Draft.model_validate_json(urlsafe_b64decode(data + b"=" * (-len(data) % 4)))


def update_case(session: Session, draft: Draft) -> int:
    # A draft ID doubles as the observation ID so a confirmation retry is idempotent.
    case_id = str(draft.case_id)
    insert = sqlite_insert if session.get_bind().dialect.name == "sqlite" else postgres_insert
    statement = insert(case_observations).values(
        id=str(draft.id),
        case_id=case_id,
        clue_id=draft.clue_id,
        state=draft.state,
        source="farmer",
    )
    session.execute(statement.on_conflict_do_nothing(index_elements=["id"]))
    return session.scalar(
        select(func.count())
        .select_from(case_observations)
        .where(case_observations.c.case_id == case_id)
    )
