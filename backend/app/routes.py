from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import select, update
from sqlalchemy.orm import Session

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


@router.get("", response_model=list[FarmOutput])
def list_farms(request: Request):
    with Session(request.app.state.engine) as session:
        return session.scalars(select(Farm).order_by(Farm.name, Farm.id)).all()


@router.post("", response_model=FarmOutput, status_code=201)
def create_farm(body: FarmInput, request: Request):
    with Session(request.app.state.engine, expire_on_commit=False) as session:
        farm = Farm(**body.model_dump())
        session.add(farm)
        session.commit()
        return farm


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
