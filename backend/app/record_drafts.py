"""WP14: turn one free-form record sentence into a draft the farmer must confirm.

Rules only (no LLM call). The sentence is kept verbatim as the record note, so pesticide
names stay exactly as the farmer wrote them; nothing is recommended, corrected or inferred.
Nothing is saved until the signed draft is confirmed.
"""

import re
from base64 import urlsafe_b64decode, urlsafe_b64encode
from datetime import UTC, date, datetime
from hmac import compare_digest, digest
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, StrictBool, ValidationError
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.agent.routes import PrivateInputRoute
from app.models import Farm, Record, StatusChange
from app.record_dates import DATE_RULE_VERSION, interpret_record_date
from app.schemas import Kind, Status
from app.weather.summary import KST

DRAFT_RULE_VERSION = "record-drafts-1"
MAX_DRAFT_TEXT = 500
KIND_LABELS: dict[str, str] = {
    "watering": "물주기",
    "fertilizing": "비료",
    "spraying": "방제",
    "symptom": "증상 관찰",
    "other": "기타",
}
# Bounded keyword rules. More than one matching kind is treated as ambiguous, never guessed.
_KIND_RULES: dict[str, re.Pattern] = {
    "watering": re.compile(r"물\s*(?:을|를)?\s*(?:줬|주었|주고|줌|줬어|댔|대고)|관수|물주기|급수"),
    "fertilizing": re.compile(r"비료|거름|퇴비|추비|시비"),
    "spraying": re.compile(r"방제|농약|살포|살균제|살충제|약\s*(?:을|를)?\s*(?:쳤|치고|뿌|줬|했)"),
    "symptom": re.compile(
        r"반점|무늬|(?<![가-힣])점(?!심|검|수)|시들|말랐|마름|썩|물러|무름|증상|구멍|노랗|누렇|갈색|검게|병(?:이|든|들)"
    ),
}


def kst_today() -> date:
    return datetime.now(UTC).astimezone(KST).date()


def detect_kinds(text: str) -> list[str]:
    return [kind for kind, pattern in _KIND_RULES.items() if pattern.search(text)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class DraftRequest(Input):
    text: str = Field(min_length=1, max_length=MAX_DRAFT_TEXT)
    kind: Kind | None = None
    recorded_on: date | None = None


class RecordDraft(Input):
    id: UUID
    farm_id: UUID
    recorded_on: date
    kind: Kind
    notes: str = Field(min_length=1, max_length=MAX_DRAFT_TEXT)
    status: Status = "done"


class ConfirmRequest(Input):
    draft_token: str = Field(max_length=4096, pattern=r"^[A-Za-z0-9_-]+\.[a-f0-9]{64}$")
    confirmed: StrictBool


def sign(draft: RecordDraft, key: bytes) -> str:
    data = urlsafe_b64encode(draft.model_dump_json().encode()).rstrip(b"=")
    return f"{data.decode()}.{digest(key, b'record-draft:' + data, 'sha256').hex()}"


def read(token: str, key: bytes) -> RecordDraft:
    encoded, signature = token.split(".", 1)
    data = encoded.encode("ascii")
    if not compare_digest(digest(key, b"record-draft:" + data, "sha256").hex(), signature):
        raise ValueError("unverified draft")
    return RecordDraft.model_validate_json(urlsafe_b64decode(data + b"=" * (-len(data) % 4)))


router = APIRouter(
    prefix="/farms/{farm_id}/record-drafts", tags=["record drafts"], route_class=PrivateInputRoute
)


def _require_farm(session: Session, farm_id: UUID):
    if session.get(Farm, str(farm_id)) is None:
        raise HTTPException(404, "밭을 찾을 수 없습니다.")


@router.post("")
def preview(farm_id: UUID, body: DraftRequest, request: Request):
    with Session(request.app.state.engine) as session:
        _require_farm(session, farm_id)
    today = kst_today()
    date_part = interpret_record_date(body.text, today)
    recorded_on = body.recorded_on
    date_info = {
        "status": "chosen" if recorded_on else date_part.status,
        "start": date_part.start,
        "end": date_part.end,
        "assumed_year": date_part.assumed_year,
        "rule_version": DATE_RULE_VERSION,
        "reference_date": today,
    }
    if recorded_on is None and date_part.status == "resolved":
        if date_part.start != date_part.end:
            date_info["status"] = "unresolved"
        else:
            recorded_on = date_part.start
    kinds = detect_kinds(body.text)
    kind = body.kind or (kinds[0] if len(kinds) == 1 else None)

    question = question_kind = None
    if recorded_on is None:
        question_kind = "date"
        question = (
            "기간 대신 작업한 하루 날짜를 알려 주세요."
            if date_part.status == "resolved"
            else date_part.question or "기록할 날짜를 알려 주세요."
        )
    elif kind is None:
        question_kind = "kind"
        question = "어떤 작업이었나요?"

    token = draft = None
    if question is None:
        data = RecordDraft(
            id=uuid4(), farm_id=farm_id, recorded_on=recorded_on, kind=kind, notes=body.text
        )
        token = sign(data, request.app.state.agent_draft_key)
        draft = {**data.model_dump(exclude={"id", "farm_id"}), "kind_label": KIND_LABELS[kind]}
    return {
        "status": "needs_input" if question else "ready",
        "mode": "rules",
        "rule_version": DRAFT_RULE_VERSION,
        "date": date_info,
        "detected_kinds": kinds,
        "question": question,
        "question_kind": question_kind,
        "kind_options": [{"value": key, "label": label} for key, label in KIND_LABELS.items()],
        "draft": draft,
        "draft_token": token,
    }


@router.post("/confirm", status_code=201)
def confirm(farm_id: UUID, body: ConfirmRequest, request: Request):
    if not body.confirmed:
        raise HTTPException(422, "기록 내용을 확인한 뒤 저장하세요.")
    try:
        draft = read(body.draft_token, request.app.state.agent_draft_key)
    except (ValueError, ValidationError):
        raise HTTPException(422, "초안을 다시 만들고 내용을 확인하세요.") from None
    if draft.farm_id != farm_id:
        raise HTTPException(404, "해당 밭의 기록 초안을 찾을 수 없습니다.")
    with Session(request.app.state.engine, expire_on_commit=False) as session:
        _require_farm(session, farm_id)
        existing = session.get(Record, str(draft.id))
        if existing is not None:  # A retry after a lost response returns the same record.
            return _output(existing)
        record = Record(
            id=str(draft.id),
            farm_id=str(farm_id),
            recorded_on=draft.recorded_on,
            kind=draft.kind,
            notes=draft.notes,
            status=draft.status,
        )
        session.add(record)
        session.flush()
        session.add(
            StatusChange(
                record_id=record.id, status=record.status, version=1, changed_at=datetime.now(UTC)
            )
        )
        try:
            session.commit()
        except IntegrityError:  # A concurrent confirm of the same draft already saved it.
            session.rollback()
            return _output(session.get(Record, str(draft.id)))
        return _output(record)


def _output(record: Record) -> dict:
    return {
        "id": record.id,
        "farm_id": record.farm_id,
        "recorded_on": record.recorded_on,
        "kind": record.kind,
        "notes": record.notes,
        "status": record.status,
        "version": record.version,
    }
