"""Refresh the imported farm grid while reusing its stored NCPMS evidence."""

import threading
import time
from datetime import UTC
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import checklists
from app.checklists import ChecklistOutput, ImportInput, aware, batch_view, persist_generated, stamp
from app.forecast import ForecastError, fetch_forecast, release_time
from app.models import ChecklistBatch
from app.routes import farm_exists

router = APIRouter(prefix="/farms/{farm_id}/checklists", tags=["checklists"])


class RefreshInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    batch_id: UUID


class RefreshOutput(ChecklistOutput):
    refresh_result: Literal["updated", "already_current"]


class RefreshGuard:
    def __init__(self):
        self.lock = threading.Lock()
        self.attempts = {}


def latest_batch(session, farm_id):
    return session.scalar(
        select(ChecklistBatch)
        .where(ChecklistBatch.farm_id == str(farm_id))
        .order_by(
            ChecklistBatch.issued_at.desc(),
            ChecklistBatch.generated_at.desc(),
            ChecklistBatch.id.desc(),
        )
    )


@router.post("/refresh", response_model=RefreshOutput)
def refresh(farm_id: UUID, body: RefreshInput, request: Request):
    engine = request.app.state.engine
    now = checklists.utc_now()
    target = release_time(now)
    with Session(engine) as session:
        farm_exists(session, farm_id)
        batch = latest_batch(session, farm_id)
        if batch is None:
            raise HTTPException(409, "먼저 저장한 NCPMS 상세·예보 원본으로 점검표를 만들어 주세요.")
        if batch.id != str(body.batch_id):
            raise HTTPException(409, "점검표가 변경됐어요. 새로고침 후 다시 시도해 주세요.")
        if aware(batch.issued_at) >= target:
            return batch_view(session, batch) | {"refresh_result": "already_current"}
        source = batch.payload
        nx, ny = source["forecast"]["nx"], source["forecast"]["ny"]
        texts = {i["evidence"]["field"]: i["evidence"]["text"] for i in source["items"]}
        stored_evidence = {i["evidence"]["field"]: i["evidence"] for i in source["items"]}
    key = request.app.state.settings.forecast_api_key.get_secret_value().strip()
    if not key:
        raise HTTPException(
            503,
            "서버 루트 .env에 ShortTerm_Forecast_OPENAPI_KEY를 설정하고 백엔드를 재시작해 주세요.",
        )
    guard = request.app.state.refresh_guard
    if not guard.lock.acquire(blocking=False):
        raise HTTPException(429, "예보를 갱신 중이에요. 잠시 후 다시 확인해 주세요.")
    try:
        moment = time.monotonic()
        guard.attempts = {k: v for k, v in guard.attempts.items() if moment - v < 30}
        attempt_key = (nx, ny, target.isoformat())
        if attempt_key in guard.attempts:
            raise HTTPException(
                429, "연속 갱신은 30초 뒤 다시 시도해 주세요. 기존 점검표는 유지됩니다."
            )
        guard.attempts[attempt_key] = moment
        try:
            forecast = fetch_forecast(key, nx, ny, target)
            data = ImportInput(
                ncpms={
                    "service": {
                        "cropName": "고추",
                        "sickNameKor": "탄저병",
                        "symptoms": texts["symptoms"],
                        "developmentCondition": texts["developmentCondition"],
                    }
                },
                forecast=forecast,
                confirmed_mapping=True,
            )
            payload, release = checklists.generate(data, checklists.utc_now())
            if payload["forecast"]["state"] != "available":
                raise ValueError
        except ForecastError as exc:
            raise HTTPException(502, str(exc)) from None
        except (ValueError, KeyError, TypeError):
            raise HTTPException(
                502, "새 예보의 필수 항목을 확인하지 못했어요. 기존 점검표는 유지됩니다."
            ) from None
        # An import may have completed while the external request was in flight.
        with Session(engine) as session:
            current = latest_batch(session, farm_id)
            if current.id != str(body.batch_id):
                raise HTTPException(409, "다른 작업에서 점검표가 변경됐어요. 새로고침해 주세요.")
        payload["forecast"].update(source="kma_api", collected_at_kst=stamp(checklists.utc_now()))
        for item in payload["items"]:
            item["evidence"] = stored_evidence[item["evidence"]["field"]].copy()
        result = persist_generated(engine, farm_id, payload, release, now.astimezone(UTC))
        return result | {"refresh_result": "updated"}
    finally:
        guard.lock.release()
