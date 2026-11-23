from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import and_, insert, or_, select, update
from sqlalchemy.orm import Session

from app.demo_access import FIXED_DEMO_FARM_ID, fixed_demo_present, visitor_farms
from app.models import Farm, Record, StatusChange
from app.schemas import (
    ChangeOutput,
    FarmInput,
    FarmOutput,
    RecordInput,
    RecordOutput,
    StatusInput,
)

router = APIRouter(prefix="/farms", tags=["local-demo"])


def farm_exists(session, farm_id):
    if session.get(Farm, str(farm_id)) is None:
        raise HTTPException(404, "밭을 찾을 수 없습니다.")


def find_record(session, farm_id, record_id):
    farm_exists(session, farm_id)
    record = session.get(Record, str(record_id))
    if record is None or record.farm_id != str(farm_id):
        raise HTTPException(404, "기록을 찾을 수 없습니다.")
    return record


def demo_session(request: Request) -> dict | None:
    """The authorised demo session, or None when demo auth is off (local development)."""
    return getattr(request.state, "demo_session", None)


def farm_view(farm: Farm, owner: str | None, account: dict | None) -> FarmOutput:
    role = account["role"] if account else "admin"
    visitor = account["visitor_id"] if account else None
    editable = role == "admin" or (role == "visitor" and owner is not None and owner == visitor)
    return FarmOutput.model_validate(farm).model_copy(update={
        "shared": owner is None, "editable": editable,
    })


@router.get("", response_model=list[FarmOutput])
def list_farms(request: Request):
    account = demo_session(request)
    statement = (
        select(Farm, visitor_farms.c.visitor_id)
        .outerjoin(visitor_farms, visitor_farms.c.farm_id == Farm.id)
        .order_by(Farm.name, Farm.id)
    )
    with Session(request.app.state.engine) as session:
        # With the fixed demo in place, it is the only shared farm reviewers and visitors see.
        shared = visitor_farms.c.visitor_id.is_(None)
        if account and account["role"] != "admin" and fixed_demo_present(session.connection()):
            shared = and_(shared, Farm.id == FIXED_DEMO_FARM_ID)
        if account and account["role"] == "reviewer":
            statement = statement.where(shared)
        elif account and account["role"] == "visitor":
            # The shared demo farm and this visitor's own farms; other visitors stay hidden.
            statement = statement.where(or_(
                shared, visitor_farms.c.visitor_id == account["visitor_id"],
            ))
        return [farm_view(farm, owner, account) for farm, owner in session.execute(statement)]


@router.post("", response_model=FarmOutput, status_code=201)
def create_farm(body: FarmInput, request: Request):
    account = demo_session(request)
    owner = account["visitor_id"] if account and account["role"] == "visitor" else None
    with Session(request.app.state.engine, expire_on_commit=False) as session:
        farm = Farm(**body.model_dump())
        session.add(farm)
        session.flush()
        if owner is not None:
            session.execute(insert(visitor_farms).values(
                farm_id=farm.id, visitor_id=owner, created_at=datetime.now(UTC),
            ))
        session.commit()
        return farm_view(farm, owner, account)


@router.get("/{farm_id}/records", response_model=list[RecordOutput])
def list_records(farm_id: UUID, request: Request):
    with Session(request.app.state.engine) as session:
        farm_exists(session, farm_id)
        return session.scalars(
            select(Record)
            .where(Record.farm_id == str(farm_id))
            .order_by(Record.recorded_on.desc(), Record.id)
        ).all()


@router.post("/{farm_id}/records", response_model=RecordOutput, status_code=201)
def create_record(farm_id: UUID, body: RecordInput, request: Request):
    with Session(request.app.state.engine, expire_on_commit=False) as session:
        farm_exists(session, farm_id)
        record = Record(farm_id=str(farm_id), **body.model_dump())
        session.add(record)
        session.flush()
        session.add(
            StatusChange(
                record_id=record.id,
                status=record.status,
                version=1,
                changed_at=datetime.now(UTC),
            )
        )
        session.commit()
        return record


@router.patch("/{farm_id}/records/{record_id}/status", response_model=RecordOutput)
def change_status(farm_id: UUID, record_id: UUID, body: StatusInput, request: Request):
    with Session(request.app.state.engine, expire_on_commit=False) as session:
        record = find_record(session, farm_id, record_id)
        if record.version != body.version:
            raise HTTPException(409, "기록이 변경되었습니다. 새로고침 후 다시 시도하세요.")
        if record.status == body.status:
            return record
        result = session.execute(
            update(Record)
            .where(Record.id == record.id, Record.version == body.version)
            .values(status=body.status, version=body.version + 1)
        )
        if result.rowcount != 1:
            raise HTTPException(409, "기록이 변경되었습니다. 새로고침 후 다시 시도하세요.")
        session.add(
            StatusChange(
                record_id=record.id,
                status=body.status,
                version=body.version + 1,
                changed_at=datetime.now(UTC),
            )
        )
        session.commit()
        session.refresh(record)
        return record


@router.get("/{farm_id}/records/{record_id}/history", response_model=list[ChangeOutput])
def history(farm_id: UUID, record_id: UUID, request: Request):
    with Session(request.app.state.engine) as session:
        find_record(session, farm_id, record_id)
        return session.scalars(
            select(StatusChange)
            .where(StatusChange.record_id == str(record_id))
            .order_by(StatusChange.version)
        ).all()
