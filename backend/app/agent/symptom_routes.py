"""Symptom check endpoints. GET paths compute without saving (reviewers too); POST paths are
for admins and visitors in their own farms. The model is only used on POST suggest."""

from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.agent.symptoms import (
    MAX_TEXT,
    State,
    assess,
    crop_of,
    decode_image,
    model_suggest,
    observable_signs,
    rule_suggest,
    save,
    symptom_cases,
)
from app.routes import farm_exists
from app.weather.pattern import farm_grid

router = APIRouter(prefix="/farms/{farm_id}/symptoms", tags=["symptom check"])
ClueId = Annotated[str, Field(pattern=r"^[A-Za-z0-9_.-]{1,80}$")]


class ObservationIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    clue_id: ClueId
    state: State


class SuggestIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    text: str = Field(default="", max_length=MAX_TEXT)
    image_jpeg_b64: str | None = Field(default=None, max_length=2_100_000)


class SaveIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    text: str = Field(default="", max_length=MAX_TEXT)
    observations: list[ObservationIn] = Field(default_factory=list, max_length=24)
    keep_record: bool = True


def _session(request: Request, farm_id: UUID):
    session = Session(request.app.state.engine)
    try:
        farm_exists(session, farm_id)
    except HTTPException:
        session.close()
        raise
    return session


def _failure():
    return HTTPException(503, "증상 점검 자료를 불러오지 못했어요. 잠시 후 다시 시도해 주세요.")


def _parse(obs: str) -> list[dict]:
    found = []
    for part in [item for item in obs.split(",") if item][:24]:
        clue, _, state = part.partition(":")
        try:
            item = ObservationIn(clue_id=clue, state=state or "support")
        except ValueError:
            raise HTTPException(422, "관측 입력을 확인하세요.") from None
        found.append(item.model_dump())
    return found


@router.get("/signs")
def signs(request: Request, farm_id: UUID):
    try:
        with _session(request, farm_id) as session:
            _, crop_id = crop_of(session, str(farm_id))
            listed = observable_signs(session, crop_id)
    except SQLAlchemyError:
        raise _failure() from None
    return {"signs": listed, "ready": bool(listed)}


@router.get("/suggest")
def suggest_with_rules(request: Request, farm_id: UUID,
                       text: str = Query(default="", max_length=MAX_TEXT)):
    try:
        with _session(request, farm_id) as session:
            _, crop_id = crop_of(session, str(farm_id))
            listed = observable_signs(session, crop_id)
    except SQLAlchemyError:
        raise _failure() from None
    return {"mode": "rules", "suggestions": rule_suggest(text, listed), "signs": listed}


@router.post("/suggest")
def suggest_with_model(request: Request, farm_id: UUID, body: SuggestIn):
    try:
        image = decode_image(body.image_jpeg_b64)
    except ValueError as error:
        raise HTTPException(422, str(error)) from None
    try:
        with _session(request, farm_id) as session:
            _, crop_id = crop_of(session, str(farm_id))
            listed = observable_signs(session, crop_id)
    except SQLAlchemyError:
        raise _failure() from None
    provider = request.app.state.symptom_provider
    found = model_suggest(provider, body.text, listed, image) if provider and listed else None
    if found is None:
        return {"mode": "rules", "suggestions": rule_suggest(body.text, listed), "signs": listed}
    return {"mode": "model", "suggestions": found, "signs": listed}


@router.get("/assess")
def assess_without_saving(request: Request, farm_id: UUID,
                          obs: str = Query(default="", max_length=2000)):
    observations = _parse(obs)
    try:
        with _session(request, farm_id) as session:
            _, crop_id = crop_of(session, str(farm_id))
            return assess(session, str(farm_id), crop_id, observations) | {"saved": None}
    except SQLAlchemyError:
        raise _failure() from None


@router.post("", status_code=201)
def save_check(request: Request, farm_id: UUID, body: SaveIn):
    observations = [item.model_dump() for item in body.observations]
    try:
        with _session(request, farm_id) as session:
            _, crop_id = crop_of(session, str(farm_id))
            judgment = assess(session, str(farm_id), crop_id, observations)["judgment"]
            grid = farm_grid(session, str(farm_id))
            # Weather around this record (forecast, ~3 days), kept for later comparison.
            source = request.app.state.weather_pattern
            pattern = source.upcoming(grid, datetime.now(UTC)) if grid else None
            saved = save(session, str(farm_id), body.text, observations, body.keep_record,
                         pattern=pattern,
                         suspected=judgment["label"] if judgment["status"] == "suspected" else None)
            session.commit()
            _, crop_id = crop_of(session, str(farm_id))
            result = assess(session, str(farm_id), crop_id, observations)
    except SQLAlchemyError:
        raise _failure() from None
    return result | {"saved": saved | {"has_location": grid is not None}}


@router.get("/cases")
def recorded_cases(request: Request, farm_id: UUID):
    """Symptom checks saved on this farm, newest first: date, suspected name, signs, weather."""
    try:
        with _session(request, farm_id) as session:
            return {"cases": symptom_cases(session, str(farm_id))}
    except SQLAlchemyError:
        raise _failure() from None
