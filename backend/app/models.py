from datetime import date, datetime
from uuid import uuid4

from sqlalchemy import (
    JSON,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Table,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


def new_id() -> str:
    return str(uuid4())


class Farm(Base):
    __tablename__ = "farms"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(80))
    crop: Mapped[str] = mapped_column(String(20))
    planted_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    repeat_cropping: Mapped[bool]


class Record(Base):
    __tablename__ = "records"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    farm_id: Mapped[str] = mapped_column(ForeignKey("farms.id"), index=True)
    recorded_on: Mapped[date] = mapped_column(Date)
    kind: Mapped[str] = mapped_column(String(20))
    notes: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20))
    version: Mapped[int] = mapped_column(Integer, default=1)


class StatusChange(Base):
    __tablename__ = "status_changes"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    record_id: Mapped[str] = mapped_column(ForeignKey("records.id"), index=True)
    status: Mapped[str] = mapped_column(String(20))
    version: Mapped[int] = mapped_column(Integer)
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ChecklistTask(Base):
    __tablename__ = "checklist_tasks"
    __table_args__ = (UniqueConstraint("farm_id", "scope"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    farm_id: Mapped[str] = mapped_column(ForeignKey("farms.id"), index=True)
    scope: Mapped[str] = mapped_column(String(160))
    code: Mapped[str] = mapped_column(String(60))
    status: Mapped[str] = mapped_column(String(20), default="pending")
    version: Mapped[int] = mapped_column(Integer, default=1)


class ChecklistBatch(Base):
    __tablename__ = "checklist_batches"
    __table_args__ = (UniqueConstraint("farm_id", "digest"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    farm_id: Mapped[str] = mapped_column(ForeignKey("farms.id"), index=True)
    digest: Mapped[str] = mapped_column(String(64))
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Immutable evidence and forecast metadata for this generation.
    payload: Mapped[dict] = mapped_column(JSON)


class ChecklistChange(Base):
    __tablename__ = "checklist_changes"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    task_id: Mapped[str] = mapped_column(ForeignKey("checklist_tasks.id"), index=True)
    status: Mapped[str] = mapped_column(String(20))
    version: Mapped[int] = mapped_column(Integer)
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    source: Mapped[str] = mapped_column(String(20))


class FarmSoil(Base):
    __tablename__ = "farm_soils"
    farm_id: Mapped[str] = mapped_column(ForeignKey("farms.id"), primary_key=True)
    region_code: Mapped[str] = mapped_column(String(10))
    region_name: Mapped[str] = mapped_column(String(120))
    drainage: Mapped[dict] = mapped_column(JSON)
    suitability: Mapped[dict] = mapped_column(JSON)
    imported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(Integer, default=1)


# 0023: the farm's cultivation type for fertilizer guidance (노지재배 | 시설재배). Kept beside
# farms rather than in it, so older databases still read farms; no row means 노지재배.
farm_cultivations = Table(
    "farm_cultivations",
    Base.metadata,
    Column("farm_id", ForeignKey("farms.id"), primary_key=True),
    Column("cultivation", String(12), nullable=False),
)


def cultivation_of(session, farm_id: str) -> str:
    from sqlalchemy import select

    value = session.scalar(select(farm_cultivations.c.cultivation)
                           .where(farm_cultivations.c.farm_id == farm_id))
    return value or "노지재배"
