"""Store exact farm coordinates privately and expose only the forecast grid."""

from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import CheckConstraint, Column, Float, ForeignKey, Integer, Table, select, update
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models import Base
from app.routes import farm_exists
from app.weather.grid import kma_grid

farm_locations = Table(
    "farm_locations",
    Base.metadata,
    Column("farm_id", ForeignKey("farms.id"), primary_key=True),
    Column("latitude", Float, nullable=False),
    Column("longitude", Float, nullable=False),
    Column("grid_nx", Integer, nullable=False),
    Column("grid_ny", Integer, nullable=False),
    Column("version", Integer, nullable=False),
    CheckConstraint("latitude > -90 AND latitude < 90", name="ck_farm_location_latitude"),
    CheckConstraint("longitude BETWEEN -180 AND 180", name="ck_farm_location_longitude"),
    CheckConstraint("grid_nx BETWEEN 1 AND 149", name="ck_farm_location_nx"),
    CheckConstraint("grid_ny BETWEEN 1 AND 253", name="ck_farm_location_ny"),
    CheckConstraint("version > 0", name="ck_farm_location_version"),
)


class PrivateValidationRoute(APIRoute):
    def get_route_handler(self):
        handle = super().get_route_handler()

        async def without_input_echo(request: Request):
            try:
                return await handle(request)
            except RequestValidationError:
                return JSONResponse(status_code=422, content={"detail": "위치 입력을 확인하세요."})

        return without_input_echo


router = APIRouter(
    prefix="/farms/{farm_id}/location", tags=["local-demo"], route_class=PrivateValidationRoute
)


class LocationInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    latitude: float = Field(gt=-90, lt=90)
    longitude: float = Field(ge=-180, le=180)
    version: int = Field(ge=0, lt=2147483647)


class LocationOutput(BaseModel):
    grid_nx: int
    grid_ny: int
    version: int


def saved_grid(session: Session, farm_id: str) -> LocationOutput | None:
    row = (
        session.execute(
            select(
                farm_locations.c.grid_nx,
                farm_locations.c.grid_ny,
                farm_locations.c.version,
            ).where(farm_locations.c.farm_id == farm_id)
        )
        .mappings()
        .one_or_none()
    )
    return LocationOutput.model_validate(row) if row is not None else None


@router.get("", response_model=LocationOutput | None)
def get_location(farm_id: UUID, request: Request):
    with Session(request.app.state.engine) as session:
        farm_exists(session, farm_id)
        return saved_grid(session, str(farm_id))


@router.patch("", response_model=LocationOutput)
def save_location(farm_id: UUID, body: LocationInput, request: Request):
    try:
        nx, ny = kma_grid(body.latitude, body.longitude)
    except ValueError as error:
        raise HTTPException(422, str(error)) from None

    engine = request.app.state.engine
    values = body.model_dump() | {"grid_nx": nx, "grid_ny": ny, "version": body.version + 1}
    try:
        with Session(engine) as session, session.begin():
            farm_exists(session, farm_id)
            if body.version == 0:
                insert = sqlite_insert if engine.dialect.name == "sqlite" else postgres_insert
                statement = insert(farm_locations).values(farm_id=str(farm_id), **values)
                statement = statement.on_conflict_do_nothing(index_elements=["farm_id"])
            else:
                statement = (
                    update(farm_locations)
                    .where(
                        farm_locations.c.farm_id == str(farm_id),
                        farm_locations.c.version == body.version,
                    )
                    .values(**values)
                )
            if session.execute(statement).rowcount != 1:
                raise HTTPException(409, "밭 위치가 변경됐어요. 최신 버전을 확인해 주세요.")
    except SQLAlchemyError:
        raise HTTPException(503, "밭 위치를 저장하지 못했습니다.") from None
    return LocationOutput(grid_nx=nx, grid_ny=ny, version=body.version + 1)
