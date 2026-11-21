"""Versioned decoration layout of a farm: rectangular crop zones inside one rectangular field.

This is the farmer's own drawing for the My Farm screen. It is not a surveyed parcel, area or
planting record, and it is never used for risk rules. Every change appends a new version so the
history of how the farm was arranged is kept; older versions are never rewritten.
"""

from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import (
    JSON,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Table,
    UniqueConstraint,
    func,
    select,
)
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Base, Farm, new_id

MAX_COLUMNS, MAX_ROWS, MAX_ZONES = 64, 64, 40

farm_layouts = Table(
    "farm_layouts",
    Base.metadata,
    Column("id", String(36), primary_key=True, default=new_id),
    Column("farm_id", ForeignKey("farms.id"), nullable=False, index=True),
    Column("version", Integer, nullable=False),
    Column("columns", Integer, nullable=False),
    Column("rows", Integer, nullable=False),
    Column("zones", JSON, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint("farm_id", "version", name="uq_farm_layout_version"),
    CheckConstraint("version > 0", name="ck_farm_layout_version"),
    CheckConstraint("columns BETWEEN 1 AND 64", name="ck_farm_layout_columns"),
    CheckConstraint("rows BETWEEN 1 AND 64", name="ck_farm_layout_rows"),
)


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Zone(Input):
    # Crop codes are a front-end catalog (pepper, eggplant, napa, ...) so new decorative crops
    # need no backend change. Only "pepper" is analysed by the MVP rules elsewhere.
    crop: str = Field(pattern=r"^[a-z][a-z0-9_]{0,31}$")
    x: int = Field(ge=0, lt=MAX_COLUMNS)
    y: int = Field(ge=0, lt=MAX_ROWS)
    w: int = Field(ge=1, le=MAX_COLUMNS)
    h: int = Field(ge=1, le=MAX_ROWS)


class LayoutInput(Input):
    base_version: int = Field(ge=0, description="0 when the farm has no layout yet")
    columns: int = Field(ge=1, le=MAX_COLUMNS)
    rows: int = Field(ge=1, le=MAX_ROWS)
    zones: list[Zone] = Field(max_length=MAX_ZONES)

    @model_validator(mode="after")
    def zones_inside_field(self):
        for zone in self.zones:
            if zone.x + zone.w > self.columns or zone.y + zone.h > self.rows:
                raise ValueError("구역이 밭 밖으로 나갔습니다.")
        return self


class LayoutOutput(BaseModel):
    version: int
    columns: int
    rows: int
    zones: list[Zone]
    created_at: datetime


router = APIRouter(prefix="/farms/{farm_id}/layout", tags=["farm layout"])


def _farm(session: Session, farm_id: UUID):
    if session.get(Farm, str(farm_id)) is None:
        raise HTTPException(404, "밭을 찾을 수 없습니다.")


def _latest(session: Session, farm_id: str):
    return (
        session.execute(
            select(farm_layouts)
            .where(farm_layouts.c.farm_id == farm_id)
            .order_by(farm_layouts.c.version.desc())
            .limit(1)
        )
        .mappings()
        .one_or_none()
    )


@router.get("", response_model=LayoutOutput | None)
def get_layout(farm_id: UUID, request: Request):
    with Session(request.app.state.engine) as session:
        _farm(session, farm_id)
        row = _latest(session, str(farm_id))
        return LayoutOutput.model_validate(dict(row)) if row else None


@router.post("", response_model=LayoutOutput, status_code=201)
def save_layout(farm_id: UUID, body: LayoutInput, request: Request):
    conflict = HTTPException(409, "다른 곳에서 밭 구역이 바뀌었어요. 다시 불러온 뒤 저장해 주세요.")
    with Session(request.app.state.engine) as session:
        _farm(session, farm_id)
        current = session.scalar(
            select(func.max(farm_layouts.c.version)).where(farm_layouts.c.farm_id == str(farm_id))
        )
        if (current or 0) != body.base_version:
            raise conflict
        values = {
            "id": new_id(),
            "farm_id": str(farm_id),
            "version": body.base_version + 1,
            "columns": body.columns,
            "rows": body.rows,
            "zones": [zone.model_dump() for zone in body.zones],
            "created_at": datetime.now(UTC),
        }
        try:
            session.execute(farm_layouts.insert().values(**values))
            session.commit()
        except IntegrityError:  # Two saves raced from the same base version.
            session.rollback()
            raise conflict from None
        return LayoutOutput.model_validate(values)
