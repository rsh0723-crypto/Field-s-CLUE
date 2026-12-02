from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import insert, select, update
from sqlalchemy.orm import Session

from app.checklists import aware
from app.routes import farm_exists
from app.weather.farm_alerts import lock_farm, prioritize_actions
from app.weather.models import alerts, farm_settings

router = APIRouter(prefix="/farms/{farm_id}/alerts", tags=["alerts"])


class AlertResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    response: Literal["needed", "not_needed"] | None


class InboxAlert(AlertResponse):
    id: UUID
    type: Literal["regional", "event", "farm"]
    basis: Literal["forecast", "confirmed_case", "own_record"]
    event_id: UUID | None
    rule_version: str
    created_at: datetime
    updated_at: datetime
    delivered_at: datetime
    version: int
    official_prediction: bool
    payload: dict


class FarmAlertSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    own_record_alerts: bool = Field(strict=True)
    version: int = Field(strict=True, ge=0)


ActionId = Annotated[str, StringConstraints(min_length=1, max_length=80)]


class PriorityInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    previous_season: str = Field(min_length=1, max_length=32)
    action_ids: list[ActionId] = Field(max_length=100)


class PriorityOutput(BaseModel):
    action_ids: list[str]


def _get_settings(session: Session, farm_id: str) -> FarmAlertSettings:
    row = (
        session.execute(
            select(farm_settings.c.own_record_alerts, farm_settings.c.version).where(
                farm_settings.c.farm_id == farm_id
            )
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        return FarmAlertSettings(own_record_alerts=False, version=0)
    return FarmAlertSettings.model_validate(row)


@router.get("/settings", response_model=FarmAlertSettings)
def get_alert_settings(farm_id: UUID, request: Request):
    with Session(request.app.state.engine) as session:
        farm_exists(session, farm_id)
        return _get_settings(session, str(farm_id))


def enable_own_record_alerts(session: Session, farm_id: str) -> FarmAlertSettings:
    """Turn on 우리 밭 기록 알림 inside the caller's transaction (the person chose it in Clue)."""
    lock_farm(session.connection(), farm_id)
    current = _get_settings(session, farm_id)
    if current.own_record_alerts:
        return current
    result = FarmAlertSettings(own_record_alerts=True, version=current.version + 1)
    if current.version == 0:
        session.execute(insert(farm_settings).values(farm_id=farm_id, **result.model_dump()))
    else:
        session.execute(update(farm_settings).where(farm_settings.c.farm_id == farm_id)
                        .values(**result.model_dump()))
    return result


@router.patch("/settings", response_model=FarmAlertSettings)
def update_alert_settings(farm_id: UUID, body: FarmAlertSettings, request: Request):
    with Session(request.app.state.engine) as session, session.begin():
        try:
            lock_farm(session.connection(), str(farm_id))
        except LookupError as error:
            raise HTTPException(404, str(error)) from None
        current = _get_settings(session, str(farm_id))
        if body.version != current.version:
            raise HTTPException(409, "알림 설정 버전을 다시 확인하세요.")
        if body.own_record_alerts == current.own_record_alerts:
            return current
        result = FarmAlertSettings(
            own_record_alerts=body.own_record_alerts,
            version=current.version + 1,
        )
        if current.version == 0:
            statement = insert(farm_settings).values(farm_id=str(farm_id), **result.model_dump())
        else:
            statement = (
                update(farm_settings)
                .where(farm_settings.c.farm_id == str(farm_id))
                .values(**result.model_dump())
            )
        session.execute(statement)
        return result


@router.post("/next-season-priority", response_model=PriorityOutput)
def next_season_priority(farm_id: UUID, body: PriorityInput, request: Request):
    with Session(request.app.state.engine) as session:
        farm_exists(session, farm_id)
        return PriorityOutput(
            action_ids=prioritize_actions(
                session.connection(),
                str(farm_id),
                body.previous_season,
                body.action_ids,
            )
        )


def _view(row):
    return {
        key: aware(row[key]) if key in {"created_at", "updated_at", "delivered_at"} else row[key]
        for key in InboxAlert.model_fields
    }


@router.get("", response_model=list[InboxAlert])
def list_alerts(farm_id: UUID, request: Request):
    with Session(request.app.state.engine) as session:
        farm_exists(session, farm_id)
        rows = session.execute(
            select(alerts)
            .where(
                alerts.c.farm_id == str(farm_id),
                alerts.c.delivered_at.is_not(None),
            )
            .order_by(alerts.c.delivered_at.desc(), alerts.c.id)
        ).mappings()
        return [_view(row) for row in rows]


@router.patch("/{alert_id}/response", response_model=AlertResponse)
def respond(farm_id: UUID, alert_id: UUID, body: AlertResponse, request: Request):
    with Session(request.app.state.engine) as session, session.begin():
        farm_exists(session, farm_id)
        changed = session.execute(
            update(alerts)
            .where(
                alerts.c.id == str(alert_id),
                alerts.c.farm_id == str(farm_id),
                alerts.c.delivered_at.is_not(None),
            )
            .values(response=body.response)
        )
        if changed.rowcount != 1:
            raise HTTPException(404, "해당 밭의 알림을 찾을 수 없습니다.")
    return body
