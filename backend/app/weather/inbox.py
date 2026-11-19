from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.checklists import aware
from app.routes import farm_exists
from app.weather.models import alerts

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
