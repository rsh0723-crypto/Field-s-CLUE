import hashlib
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import delete, insert, select, update
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect

from app.cases.models import case_observations, case_photos, cases
from app.config import ROOT
from app.knowledge.models import entities
from app.photos.images import IMAGE_FORMATS, MAX_UPLOAD_BYTES, InvalidPhoto, sanitize_photo
from app.routes import farm_exists

router = APIRouter(prefix="/farms/{farm_id}/cases", tags=["case photos"])
def _upload_root():
    # PHOTO_UPLOAD_DIR points at a persistent disk in production (Render: /var/data).
    # Without it, photos go to the repository folder, which a redeploy can erase.
    base = os.environ.get("PHOTO_UPLOAD_DIR", "").strip()
    return (Path(base) if base else ROOT / "uploads") / "case-photos"


UPLOAD_ROOT = _upload_root()
ENTITY_ID_PATTERN = r"^[A-Za-z0-9_.-]{1,80}$"
PhotoQuality = Literal["ok", "retake", "unreadable"]
ClueState = Literal["support", "counter", "unknown", "unreadable"]
OPTION_PAGE_SIZE = 50


class CaseOption(BaseModel):
    id: UUID
    opened_at: datetime

    @field_validator("opened_at")
    @classmethod
    def use_utc_for_naive_dates(cls, value: datetime) -> datetime:
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value


class CaseRegistration(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    registration_id: UUID
    season: str = Field(min_length=1, max_length=32, pattern=r"^[^\x00-\x1f\x7f]+$")


@router.post("", response_model=CaseOption, status_code=201)
def register_case(farm_id: UUID, body: CaseRegistration, request: Request):
    with Session(request.app.state.engine) as session, session.begin():
        farm_exists(session, farm_id)
        insert_case = (
            sqlite_insert if session.get_bind().dialect.name == "sqlite" else postgres_insert
        )
        statement = (
            insert_case(cases)
            .values(
                id=str(body.registration_id),
                farm_id=str(farm_id),
                season=body.season,
                opened_at=datetime.now(UTC),
                status="open",
            )
            .on_conflict_do_nothing(index_elements=[cases.c.id])
        )
        session.execute(statement)
        row = session.execute(
            select(cases.c.id, cases.c.farm_id, cases.c.season, cases.c.opened_at).where(
                cases.c.id == str(body.registration_id)
            )
        ).one()
        if row.farm_id != str(farm_id) or row.season != body.season:
            raise HTTPException(409, "새 사례의 등록 정보가 달라요.")
        return CaseOption(id=row.id, opened_at=row.opened_at)


class PartOption(BaseModel):
    id: str
    label: str


class PhotoOptions(BaseModel):
    cases: list[CaseOption]
    parts: list[PartOption]
    more_cases: bool
    more_parts: bool


@router.get("/photo-options", response_model=PhotoOptions)
def photo_options(
    farm_id: UUID,
    request: Request,
    case_offset: Annotated[int, Query(ge=0, le=2_147_483_647)] = 0,
    part_offset: Annotated[int, Query(ge=0, le=2_147_483_647)] = 0,
):
    with Session(request.app.state.engine) as session:
        farm_exists(session, farm_id)
        case_options = (
            session.execute(
                select(cases.c.id, cases.c.opened_at)
                .where(cases.c.farm_id == str(farm_id))
                .order_by(cases.c.opened_at.desc(), cases.c.id)
                .offset(case_offset)
                .limit(OPTION_PAGE_SIZE + 1)
            )
            .mappings()
            .all()
        )
        part_options = (
            session.execute(
                select(entities.c.id, entities.c.label)
                .where(entities.c.kind == "part")
                .order_by(entities.c.label, entities.c.id)
                .offset(part_offset)
                .limit(OPTION_PAGE_SIZE + 1)
            )
            .mappings()
            .all()
        )
    return {
        "cases": case_options[:OPTION_PAGE_SIZE],
        "parts": part_options[:OPTION_PAGE_SIZE],
        "more_cases": len(case_options) > OPTION_PAGE_SIZE,
        "more_parts": len(part_options) > OPTION_PAGE_SIZE,
    }


class PhotoOutput(BaseModel):
    id: UUID
    part_entity_id: str
    quality: PhotoQuality
    sha256: str
    exif_stripped: bool


class ObservationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    clue_id: str = Field(pattern=ENTITY_ID_PATTERN)
    state: ClueState
    photo_id: UUID | None = None


class ObservationOutput(ObservationInput):
    id: UUID
    source: Literal["farmer"] = "farmer"


def _case_exists(session: Session, farm_id: UUID, case_id: UUID, *, lock: bool = False) -> None:
    query = select(cases.c.id).where(
        cases.c.id == str(case_id),
        cases.c.farm_id == str(farm_id),
    )
    if lock:
        query = query.with_for_update()
    if session.scalar(query) is None:
        raise HTTPException(404, "해당 밭의 사례를 찾을 수 없습니다.")


def _entity_exists(session: Session, entity_id: str, kind: str) -> None:
    entity = session.scalar(
        select(entities.c.id).where(
            entities.c.id == entity_id,
            entities.c.kind == kind,
        )
    )
    if entity is None:
        raise HTTPException(422, "등록된 부위 또는 단서 ID를 사용하세요.")


def _photo_query(case_id: UUID, photo_id: UUID):
    return select(case_photos).where(
        case_photos.c.case_id == str(case_id),
        case_photos.c.id == str(photo_id),
    )


async def _read_photo(request: Request) -> bytearray:
    raw = bytearray()
    try:
        async for chunk in request.stream():
            if len(raw) + len(chunk) > MAX_UPLOAD_BYTES:
                raise HTTPException(413, "사진은 8 MiB까지 업로드할 수 있습니다.")
            raw.extend(chunk)
    except ClientDisconnect:
        raise HTTPException(400, "사진 업로드 연결이 끊겼습니다.") from None
    return raw


def _save_photo(engine, farm_id, case_id, part_entity_id, quality, raw, media_type, upload_id):
    photo_id = upload_id or uuid4()
    filename = f"{photo_id}.jpg"
    target = UPLOAD_ROOT / filename
    written = False
    try:
        with Session(engine) as session, session.begin():
            if upload_id is not None and engine.dialect.name == "sqlite":
                session.connection().exec_driver_sql("BEGIN IMMEDIATE")
            _case_exists(session, farm_id, case_id, lock=upload_id is not None)
            _entity_exists(session, part_entity_id, "part")
            cleaned = sanitize_photo(raw, media_type)
            digest = hashlib.sha256(cleaned).hexdigest()
            photo = PhotoOutput(
                id=photo_id,
                part_entity_id=part_entity_id,
                quality=quality,
                sha256=digest,
                exif_stripped=True,
            )
            if upload_id is not None:
                previous = session.execute(
                    select(case_photos).where(case_photos.c.id == str(photo_id))
                ).first()
                if previous is not None:
                    if (
                        previous.case_id == str(case_id)
                        and previous.part_entity_id == part_entity_id
                        and previous.quality == quality
                        and previous.sha256 == digest
                        and previous.exif_stripped
                        and previous.stored_path == f"case-photos/{filename}"
                        and target.is_file()
                    ):
                        return photo
                    raise HTTPException(409, "이 촬영본의 기존 저장 요청과 정보가 다릅니다.")
            UPLOAD_ROOT.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as stream:
                written = True
                stream.write(cleaned)
            session.execute(
                insert(case_photos).values(
                    id=str(photo_id),
                    case_id=str(case_id),
                    part_entity_id=part_entity_id,
                    stored_path=f"case-photos/{filename}",
                    sha256=digest,
                    quality=quality,
                    exif_stripped=True,
                )
            )
    except InvalidPhoto as error:
        raise HTTPException(422, str(error)) from None
    except (OSError, SQLAlchemyError):
        if written:
            try:
                target.unlink(missing_ok=True)
            except OSError:
                raise HTTPException(503, "사진 저장을 정리하지 못했습니다.") from None
        raise HTTPException(503, "사진을 저장하지 못했습니다.") from None
    return photo


@router.post(
    "/{case_id}/photos",
    response_model=PhotoOutput,
    status_code=201,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                media_type: {"schema": {"type": "string", "format": "binary"}}
                for media_type in IMAGE_FORMATS
            },
        },
    },
)
async def upload_photo(
    farm_id: UUID,
    case_id: UUID,
    request: Request,
    part_entity_id: Annotated[str, Query(pattern=ENTITY_ID_PATTERN)],
    quality: PhotoQuality,
    upload_id: UUID | None = None,
):
    media_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if media_type not in IMAGE_FORMATS:
        raise HTTPException(415, "JPEG 또는 PNG 사진을 사용하세요.")
    if request.headers.get("content-encoding", "identity").lower() != "identity":
        raise HTTPException(415, "압축 전송되지 않은 이미지 본문을 사용하세요.")
    raw = await _read_photo(request)
    return await run_in_threadpool(
        _save_photo,
        request.app.state.engine,
        farm_id,
        case_id,
        part_entity_id,
        quality,
        raw,
        media_type,
        upload_id,
    )


@router.post("/{case_id}/observations", response_model=ObservationOutput, status_code=201)
def record_observation(farm_id: UUID, case_id: UUID, body: ObservationInput, request: Request):
    observation_id = uuid4()
    try:
        with Session(request.app.state.engine) as session, session.begin():
            _case_exists(session, farm_id, case_id)
            _entity_exists(session, body.clue_id, "clue")
            if (
                body.photo_id is not None
                and session.execute(_photo_query(case_id, body.photo_id)).first() is None
            ):
                raise HTTPException(404, "해당 사례의 사진을 찾을 수 없습니다.")
            session.execute(
                insert(case_observations).values(
                    id=str(observation_id),
                    case_id=str(case_id),
                    source="farmer",
                    clue_id=body.clue_id,
                    state=body.state,
                    photo_id=str(body.photo_id) if body.photo_id is not None else None,
                )
            )
    except IntegrityError:
        raise HTTPException(409, "사진 또는 사례가 변경됐습니다. 다시 확인하세요.") from None
    return ObservationOutput(id=observation_id, **body.model_dump())


@router.delete("/{case_id}/photos/{photo_id}", status_code=204)
def delete_photo(farm_id: UUID, case_id: UUID, photo_id: UUID, request: Request) -> Response:
    engine = request.app.state.engine
    try:
        with Session(engine) as session, session.begin():
            if engine.dialect.name == "sqlite":
                session.connection().exec_driver_sql("BEGIN IMMEDIATE")
            _case_exists(session, farm_id, case_id)
            photo = session.execute(_photo_query(case_id, photo_id).with_for_update()).first()
            if photo is None:
                raise HTTPException(404, "해당 사례의 사진을 찾을 수 없습니다.")
            filename = f"{photo_id}.jpg"
            if photo.stored_path != f"case-photos/{filename}":
                raise HTTPException(409, "등록된 사진의 저장 정보를 확인하세요.")
            session.execute(
                update(case_observations)
                .where(
                    case_observations.c.case_id == str(case_id),
                    case_observations.c.photo_id == str(photo_id),
                )
                .values(photo_id=None)
            )
            session.execute(
                delete(case_photos).where(
                    case_photos.c.case_id == str(case_id),
                    case_photos.c.id == str(photo_id),
                )
            )
            # If the file is already absent, retry can still clear any leftover database row.
            (UPLOAD_ROOT / filename).unlink(missing_ok=True)
    except (OSError, SQLAlchemyError):
        raise HTTPException(503, "사진을 삭제하지 못했습니다. 다시 시도하세요.") from None
    return Response(status_code=204)
