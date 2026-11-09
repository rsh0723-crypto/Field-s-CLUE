"""Offline prototype migration: normalize source JSON, generate tasks, persist responses."""

import hashlib
import html
import json
import re
from datetime import UTC, datetime, timedelta, timezone
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import ChecklistBatch, ChecklistChange, ChecklistTask
from app.routes import farm_exists
from app.schemas import ChangeOutput

router = APIRouter(prefix="/farms/{farm_id}/checklists", tags=["checklists"])
KST = timezone(timedelta(hours=9))
ChecklistStatus = Literal["pending", "done", "later", "unsure"]
MAX_BODY = 3 * 1024 * 1024


def utc_now():
    return datetime.now(UTC)


class LegacyResponse(BaseModel):
    key: str = Field(max_length=240)
    status_code: ChecklistStatus
    updated_at_kst: datetime


class LegacyStore(BaseModel):
    schema_version: Literal[1]
    responses: list[LegacyResponse] = Field(max_length=1000)


class ImportInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ncpms: dict
    forecast: dict
    legacy_responses: LegacyStore | None = None
    confirmed_mapping: Literal[True]


class ResponseInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: ChecklistStatus
    version: int = Field(ge=1)


class TaskOutput(BaseModel):
    id: str
    code: str
    title: str
    status: ChecklistStatus
    version: int
    evidence: dict
    forecast_evidence: list[dict]


class ChecklistOutput(BaseModel):
    id: str
    farm_id: str
    generated_at: str
    forecast: dict
    items: list[TaskOutput]
    remaining: int
    official_prediction: Literal[False] = False


class ChecklistHistory(ChangeOutput):
    status: ChecklistStatus
    source: str


def plain(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 30000:
        raise ValueError("NCPMS 근거 필드를 확인하세요.")
    value = re.sub(r"<br\s*/?>", "\n", value, flags=re.I)
    return html.unescape(re.sub(r"<[^>]*>", "", value)).strip()


def stamp(value):
    return value.astimezone(KST).isoformat()


def aware(value):
    # SQLite reads timezone-aware columns back as naive UTC.
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value


def generate(body, now):
    try:
        disease = body.ncpms["service"]
        if disease["cropName"] != "고추" or disease["sickNameKor"] != "탄저병":
            raise ValueError("고추 탄저병 상세정보만 가져올 수 있습니다.")
        texts = {k: plain(disease.get(k)) for k in ("symptoms", "developmentCondition")}
        response = body.forecast["response"]
        if response["header"]["resultCode"] != "00":
            raise ValueError("성공한 기상청 예보 응답이 아닙니다.")
        raw = response["body"]["items"]["item"]
        if not isinstance(raw, list) or not 1 <= len(raw) <= 10000:
            raise ValueError("예보 항목 수를 확인하세요.")
        if int(response["body"]["totalCount"]) != len(raw):
            raise ValueError("예보 페이지가 일부만 있습니다. 전체 응답을 준비하세요.")
        release = None
        grid = None
        points = {}
        wanted = {"TMP", "REH", "POP", "PTY", "PCP"}
        for row in raw:
            current = datetime.strptime(row["baseDate"] + row["baseTime"], "%Y%m%d%H%M")
            current = current.replace(tzinfo=KST)
            coords = (int(row["nx"]), int(row["ny"]))
            if not (1 <= coords[0] <= 149 and 1 <= coords[1] <= 253):
                raise ValueError("예보 격자 범위를 확인하세요.")
            if release is not None and (release != current or grid != coords):
                raise ValueError("여러 발표 시각 또는 격자가 섞여 있습니다.")
            release, grid = current, coords
            if row["category"] not in wanted:
                continue
            when = datetime.strptime(row["fcstDate"] + row["fcstTime"], "%Y%m%d%H%M")
            when = when.replace(tzinfo=KST)
            values = points.setdefault(when, {})
            if row["category"] in values:
                raise ValueError("같은 시각의 예보 항목이 중복됩니다.")
            values[row["category"]] = str(row["fcstValue"]).strip()
        if release is None or release > now or not points:
            raise ValueError("발표 시각 또는 예보 범위를 확인하세요.")
        for when, values in points.items():
            if set(values) != wanted or when <= release:
                raise ValueError("예보의 필수 항목이 없거나 대상 시각이 잘못됐습니다.")
            if not all(values.values()) or values["PTY"] not in {"0", "1", "2", "3", "4"}:
                raise ValueError("강수형태 또는 빈 예보값을 확인하세요.")
            if not (-100 <= float(values["TMP"]) <= 100):
                raise ValueError("기온 범위를 확인하세요.")
            if not (0 <= float(values["REH"]) <= 100 and 0 <= float(values["POP"]) <= 100):
                raise ValueError("습도 또는 강수확률 범위를 확인하세요.")
        selected = {k: v for k, v in sorted(points.items()) if k >= now}
        rain = [
            {"time_kst": stamp(k), "precipitation_type": v["PTY"], "precipitation_raw": v["PCP"]}
            for k, v in selected.items()
            if v["PTY"] in {"1", "2", "4"}
        ]
        specs = [
            ("inspect-fruit", "과실에 의심 증상이 있는지 확인", "symptoms"),
            (
                "check-previous-disease",
                "이전에 병든 부위와 잔재물의 관리 여부 확인",
                "developmentCondition",
            ),
        ]
        if rain:
            specs.append(
                ("rain-fruit-check", "비 예보 전후 과실 상태 확인", "developmentCondition")
            )
        tasks = []
        for code, title, field in specs:
            scope = f"rain:{stamp(release)}" if code == "rain-fruit-check" else f"basic:{code}"
            tasks.append(
                {
                    "code": code,
                    "scope": scope,
                    "title": title,
                    "evidence": {
                        "source": "NCPMS",
                        "service_code": "SVC05",
                        "sick_key": "D00000195",
                        "field": field,
                        "text": texts[field],
                    },
                    "forecast_evidence": rain if code == "rain-fruit-check" else [],
                }
            )
        payload = {
            "forecast": {
                "issued_at_kst": stamp(release),
                "nx": grid[0],
                "ny": grid[1],
                "first_point_kst": stamp(min(points)),
                "last_point_kst": stamp(max(points)),
                "selected_points": len(selected),
                "rain_points": len(rain),
                "state": "available" if selected else "no_future_points",
            },
            "items": tasks,
        }
        return payload, release
    except (KeyError, TypeError, OverflowError, AttributeError) as exc:
        raise ValueError("NCPMS 상세 JSON 또는 기상청 원본 JSON의 형식을 확인하세요.") from exc


def batch_view(session, batch):
    payload = batch.payload
    tasks = {
        t.scope: t
        for t in session.scalars(
            select(ChecklistTask).where(ChecklistTask.farm_id == batch.farm_id)
        )
    }
    items = []
    for spec in payload["items"]:
        task = tasks[spec["scope"]]
        items.append(
            {k: v for k, v in spec.items() if k != "scope"}
            | {"id": task.id, "status": task.status, "version": task.version}
        )
    forecast = payload["forecast"].copy()
    last = datetime.fromisoformat(forecast["last_point_kst"])
    forecast["expired"] = last < utc_now()
    forecast["state"] = "no_future_points" if forecast["expired"] else forecast["state"]
    forecast["superseded"] = utc_now() >= aware(batch.issued_at) + timedelta(hours=4)
    return {
        "id": batch.id,
        "farm_id": batch.farm_id,
        "generated_at": stamp(aware(batch.generated_at)),
        "forecast": forecast,
        "items": items,
        "remaining": sum(i["status"] != "done" for i in items),
        "official_prediction": False,
    }


@router.get("/latest", response_model=ChecklistOutput | None)
def latest(farm_id: UUID, request: Request):
    with Session(request.app.state.engine) as session:
        farm_exists(session, farm_id)
        batch = session.scalar(
            select(ChecklistBatch)
            .where(ChecklistBatch.farm_id == str(farm_id))
            .order_by(
                ChecklistBatch.issued_at.desc(),
                ChecklistBatch.generated_at.desc(),
                ChecklistBatch.id.desc(),
            )
        )
        return batch_view(session, batch) if batch else None


@router.post("/import", response_model=ChecklistOutput)
async def import_sources(farm_id: UUID, request: Request):
    chunks = bytearray()
    async for chunk in request.stream():
        chunks.extend(chunk)
        if len(chunks) > MAX_BODY:
            raise HTTPException(413, "파일 합계는 3MB 이하여야 합니다.")
    try:
        body = ImportInput.model_validate_json(bytes(chunks))
        now = utc_now()
        payload, release = generate(body, now)
        legacy = {}
        if body.legacy_responses:
            if (payload["forecast"]["nx"], payload["forecast"]["ny"]) != (91, 107):
                raise ValueError("기존 응답 이전은 안동 테스트 격자 91,107만 지원합니다.")
            prefix = "farm:4717031022:91:107|disease:D00000195|"
            for entry in body.legacy_responses.responses:
                if not entry.key.startswith(prefix) or entry.key in legacy:
                    raise ValueError("기존 응답에 다른 밭 또는 중복된 키가 있습니다.")
                if entry.updated_at_kst.tzinfo is None or entry.updated_at_kst > now:
                    raise ValueError("기존 응답의 시각을 확인하세요.")
                suffix = entry.key[len(prefix) :]
                if suffix.startswith("rain:"):
                    legacy_time = datetime.fromisoformat(suffix[5:])
                    if legacy_time.tzinfo is None:
                        raise ValueError("기존 비 점검 키에 시간대가 없습니다.")
                    suffix = "rain:" + stamp(legacy_time)
                elif suffix not in {"basic:inspect-fruit", "basic:check-previous-disease"}:
                    raise ValueError("지원하지 않는 기존 점검 키입니다.")
                key = prefix + suffix
                if key in legacy:
                    raise ValueError("기존 응답에 중복된 키가 있습니다.")
                legacy[key] = entry
    except (ValidationError, ValueError) as exc:
        message = "입력 파일 형식을 확인하세요."
        if not isinstance(exc, ValidationError):
            message = str(exc)
        raise HTTPException(422, message) from None
    return persist_generated(request.app.state.engine, farm_id, payload, release, now, legacy)


def persist_generated(engine, farm_id, payload, release, now, legacy=None):
    legacy = legacy or {}
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    with Session(engine, expire_on_commit=False) as session:
        farm_exists(session, farm_id)
        batch = session.scalar(
            select(ChecklistBatch).where(
                ChecklistBatch.farm_id == str(farm_id), ChecklistBatch.digest == digest
            )
        )
        if batch:
            return batch_view(session, batch)
        try:
            for spec in payload["items"]:
                task = session.scalar(
                    select(ChecklistTask).where(
                        ChecklistTask.farm_id == str(farm_id), ChecklistTask.scope == spec["scope"]
                    )
                )
                if task is None:
                    old = legacy.get("farm:4717031022:91:107|disease:D00000195|" + spec["scope"])
                    task = ChecklistTask(
                        farm_id=str(farm_id),
                        scope=spec["scope"],
                        code=spec["code"],
                        status=old.status_code if old else "pending",
                    )
                    session.add(task)
                    session.flush()
                    session.add(
                        ChecklistChange(
                            task_id=task.id,
                            status=task.status,
                            version=1,
                            changed_at=(old.updated_at_kst if old else now).astimezone(UTC),
                            source="legacy_import" if old else "generated",
                        )
                    )
            batch = ChecklistBatch(
                farm_id=str(farm_id),
                digest=digest,
                generated_at=now.astimezone(UTC),
                issued_at=release.astimezone(UTC),
                payload=payload,
            )
            session.add(batch)
            session.commit()
        except IntegrityError:
            session.rollback()
            raise HTTPException(409, "동시에 점검표가 갱신됐습니다. 다시 불러오세요.") from None
        return batch_view(session, batch)


def find_task(session, farm_id, task_id):
    farm_exists(session, farm_id)
    task = session.get(ChecklistTask, str(task_id))
    if task is None or task.farm_id != str(farm_id):
        raise HTTPException(404, "점검 항목을 찾을 수 없습니다.")
    return task


@router.patch("/tasks/{task_id}/status")
def respond(farm_id: UUID, task_id: UUID, body: ResponseInput, request: Request):
    with Session(request.app.state.engine, expire_on_commit=False) as session:
        task = find_task(session, farm_id, task_id)
        if task.version != body.version:
            raise HTTPException(409, "응답이 변경됐습니다. 점검표를 새로고침하세요.")
        if task.status != body.status:
            result = session.execute(
                update(ChecklistTask)
                .where(ChecklistTask.id == task.id, ChecklistTask.version == body.version)
                .values(status=body.status, version=body.version + 1)
            )
            if result.rowcount != 1:
                raise HTTPException(409, "응답이 변경됐습니다. 점검표를 새로고침하세요.")
            session.add(
                ChecklistChange(
                    task_id=task.id,
                    status=body.status,
                    version=body.version + 1,
                    changed_at=utc_now().astimezone(UTC),
                    source="web",
                )
            )
            session.commit()
            session.refresh(task)
        return {"id": task.id, "status": task.status, "version": task.version}


@router.get("/tasks/{task_id}/history", response_model=list[ChecklistHistory])
def history(farm_id: UUID, task_id: UUID, request: Request):
    with Session(request.app.state.engine) as session:
        find_task(session, farm_id, task_id)
        entries = session.scalars(
            select(ChecklistChange)
            .where(ChecklistChange.task_id == str(task_id))
            .order_by(ChecklistChange.version)
        ).all()
        return [
            {
                "status": e.status,
                "version": e.version,
                "changed_at": aware(e.changed_at),
                "source": e.source,
            }
            for e in entries
        ]
