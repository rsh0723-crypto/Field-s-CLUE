"""Weather around a saved symptom, and a reminder when a similar forecast comes back.

Facts only: the pattern is read from the KMA short-term forecast (TMP, REH, PTY) for the ~3 days
from the moment a symptom was recorded. It is not observed weather and not a disease prediction.
Rain is the condition the official passages name for anthracnose spread ("장마기 비·바람",
"비가 많을 때"); temperature and humidity are compared as recorded facts with provisional,
configurable tolerances (not validated thresholds). Reminders follow the farm's "우리 밭 기록 알림"
setting and go to the in-app inbox only.
"""

import hmac
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Protocol
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.cases.models import case_observations, case_weather_snapshots, cases
from app.farm_location import saved_grid
from app.forecast import ForecastError, fetch_forecast, release_time
from app.knowledge.models import entities
from app.models import Record
from app.routes import farm_exists
from app.weather.alert_policy import DEFAULT_POLICY
from app.weather.farm_alerts import own_records_enabled
from app.weather.models import alerts, farm_settings
from app.weather.summary import KST, RAIN_TYPES, parse_forecast

RULE_VERSION = "weather-pattern-1"
WINDOW = timedelta(hours=72)


@dataclass(frozen=True)
class PatternRules:
    # Provisional tolerances, shown to people as "검증 전 기준". Not disease thresholds.
    temp_diff: float = 3.0
    humidity_diff: float = 10.0
    rain_ratio: float = 0.5
    min_gap_days: int = 1


DEFAULT_RULES = PatternRules()


def summarize(points: dict, start: datetime, window: timedelta = WINDOW) -> dict | None:
    """Rain hours, mean/max temperature and humidity over the window from `start`."""
    rows = sorted((when, values) for when, values in points.items()
                  if start <= when < start + window)
    if not rows:
        return None
    temps = [float(values["TMP"]) for _, values in rows]
    hums = [float(values["REH"]) for _, values in rows]
    return {
        "from": rows[0][0].astimezone(UTC).isoformat(),
        "to": rows[-1][0].astimezone(UTC).isoformat(),
        "hours": len(rows),
        "rain_hours": sum(values["PTY"] in RAIN_TYPES for _, values in rows),
        "mean_temp": round(sum(temps) / len(temps), 1),
        "max_temp": round(max(temps), 1),
        "mean_humidity": round(sum(hums) / len(hums)),
        "max_humidity": round(max(hums)),
        "source": "기상청 단기예보",
    }


class PatternSource(Protocol):
    def upcoming(self, grid: tuple[int, int], now: datetime) -> dict | None: ...


class KmaPattern:
    """Reads the latest short-term forecast for a grid; None when the key or the call fails."""

    def __init__(self, key: str):
        self.key = key

    def upcoming(self, grid, now):
        if not self.key:
            return None
        try:
            raw = fetch_forecast(self.key, grid[0], grid[1], release_time(now))
            _, _, points = parse_forecast(raw, now)
        except (ForecastError, ValueError, KeyError, TypeError):
            return None
        return summarize(points, now.astimezone(KST).replace(minute=0, second=0, microsecond=0))


def farm_grid(session: Session, farm_id: str) -> tuple[int, int] | None:
    location = saved_grid(session, farm_id)
    return (location.grid_nx, location.grid_ny) if location else None


def compare(past: dict, future: dict,
            rules: PatternRules = DEFAULT_RULES) -> tuple[bool, list[str]]:
    """Similar when rain (if it rained then) and temperature/humidity are close."""
    reasons = []
    if past["rain_hours"] > 0:
        need = max(1, round(past["rain_hours"] * rules.rain_ratio))
        if future["rain_hours"] < need:
            return False, []
        reasons.append(f"비 예보 {future['rain_hours']}시간 (그때 {past['rain_hours']}시간)")
    if abs(future["mean_temp"] - past["mean_temp"]) > rules.temp_diff:
        return False, []
    reasons.append(f"평균 기온 {future['mean_temp']}℃ (그때 {past['mean_temp']}℃)")
    if abs(future["mean_humidity"] - past["mean_humidity"]) > rules.humidity_diff:
        return False, []
    reasons.append(f"평균 습도 {future['mean_humidity']}% (그때 {past['mean_humidity']}%)")
    return True, reasons


def recorded_patterns(session: Session, farm_id: str, now: datetime, rules: PatternRules):
    """Symptom cases of this farm that kept a weather pattern, old enough to compare."""
    rows = session.execute(
        select(cases.c.id, cases.c.opened_at, case_weather_snapshots.c.payload)
        .join(case_weather_snapshots, case_weather_snapshots.c.case_id == cases.c.id)
        .where(cases.c.farm_id == farm_id)
        .order_by(cases.c.opened_at)
    ).all()
    found = []
    for case_id, opened_at, payload in rows:
        opened = opened_at if opened_at.tzinfo else opened_at.replace(tzinfo=UTC)
        if not isinstance(payload, dict) or not payload.get("pattern"):
            continue
        if now - opened < timedelta(days=rules.min_gap_days):
            continue
        found.append({"case_id": case_id, "opened_at": opened, "pattern": payload["pattern"],
                      "suspected": payload.get("suspected"),
                      "record_id": payload.get("record_id")})
    return found


def recorded_signs(session: Session, case_id: str) -> list[str]:
    """Signs the person confirmed as seen in that case (reviewed sign labels)."""
    return list(session.scalars(
        select(entities.c.label)
        .join(case_observations, case_observations.c.clue_id == entities.c.id)
        .where(case_observations.c.case_id == case_id, case_observations.c.state == "support")
        .order_by(entities.c.label)
    ))


def recorded_note(session: Session, record_id: int | None) -> str | None:
    """What the person wrote then (their own record; shown to them, never sent to a model)."""
    if not record_id:
        return None
    note = session.scalar(select(Record.notes).where(Record.id == record_id))
    return note[:200] if note else None


def when_label(day: datetime, now: datetime) -> str:
    years = now.astimezone(KST).year - day.year
    prefix = {0: "올해", 1: "작년"}.get(years, f"{day.year}년")
    return f"{prefix} {day.month}월 {day.day}일"


def check(session: Session, farm_id: str, source: PatternSource, now: datetime,
          rules: PatternRules = DEFAULT_RULES) -> dict:
    grid = farm_grid(session, farm_id)
    enabled = own_records_enabled(session.connection(), farm_id)
    base = {"alerts_enabled": enabled, "rules": rules.__dict__, "matches": [], "delivered": 0}
    if grid is None:
        return base | {"status": "no_location",
                       "message": "밭 위치를 저장하면 예보와 지난 기록을 비교할 수 있어요."}
    past = recorded_patterns(session, farm_id, now, rules)
    if not past:
        return base | {"status": "no_records",
                       "message": "날씨가 함께 저장된 증상 기록이 아직 없어요."}
    future = source.upcoming(grid, now)
    if future is None:
        return base | {"status": "no_forecast",
                       "message": "예보를 불러오지 못했어요. 잠시 후 다시 확인해 주세요."}
    make_insert = sqlite_insert if session.bind.dialect.name == "sqlite" else postgres_insert
    available = DEFAULT_POLICY.available_at(now).astimezone(UTC)
    matches = []
    for item in past:
        similar, reasons = compare(item["pattern"], future, rules)
        if not similar:
            continue
        day = item["opened_at"].astimezone(KST)
        name = f"{item['suspected']} 의심" if item.get("suspected") else "증상"
        # Remind what was seen then, so the person knows what to look for (0006).
        signs = recorded_signs(session, item["case_id"])
        note = recorded_note(session, item.get("record_id"))
        seen = f" 그때 본 단서: {', '.join(signs)}." if signs else ""
        message = (f"{when_label(day, now)} {name} 기록 때와 비슷한 날씨가 앞으로 3일 예보돼 "
                   f"있어요. ({', '.join(reasons)}){seen} 같은 부위를 살펴보고 그때 기록과 관리 "
                   "방법을 확인해 보세요. 내 기록 기반 비교이며 공식 예측이 아니에요.")
        matches.append({"case_id": item["case_id"], "recorded_at": item["opened_at"].isoformat(),
                        "suspected": item.get("suspected"), "reasons": reasons, "message": message})
        key = f"pattern:{item['case_id']}:{now.astimezone(KST).date().isoformat()}"
        session.execute(make_insert(alerts).values(
            farm_id=farm_id, type="farm", basis="own_record", dedup_key=key[:80],
            rule_version=RULE_VERSION, created_at=now, updated_at=now, available_at=available,
            version=1, official_prediction=False,
            delivered_at=now if enabled and available <= now else None,
            payload={"kind": "weather_pattern", "case_id": item["case_id"],
                     "recorded_at": item["opened_at"].isoformat(),
                     "suspected": item.get("suspected"), "rules": rules.__dict__,
                     "signs": signs, "note": note, "when": when_label(day, now),
                     "title": "지난 기록과 비슷한 날씨", "message": message,
                     "reasons": reasons, "forecast": future, "recorded": item["pattern"]},
        ).on_conflict_do_nothing(index_elements=["farm_id", "type", "dedup_key"]))
    delivered = len(matches) if enabled and available <= now else 0
    status = "matched" if matches else "no_match"
    message = ("" if matches else "앞으로 3일 예보는 지난 증상 기록 때와 비슷하지 않아요.")
    if matches and not enabled:
        message = "비슷한 날씨가 있어요. ‘우리 밭 기록 알림’을 켜면 알림함으로 받아요."
    return base | {"status": status, "matches": matches, "forecast": future,
                   "delivered": delivered, "message": message}


router = APIRouter(prefix="/farms/{farm_id}/alerts", tags=["weather pattern"])


@router.post("/pattern-check")
def pattern_check(farm_id: UUID, request: Request):
    """Compare the coming 3 days with this farm's recorded symptom weather (rules, no model)."""
    try:
        with Session(request.app.state.engine) as session, session.begin():
            farm_exists(session, farm_id)
            rules = PatternRules(min_gap_days=request.app.state.settings.pattern_min_gap_days)
            return check(session, str(farm_id), request.app.state.weather_pattern,
                         datetime.now(UTC), rules)
    except SQLAlchemyError:
        raise HTTPException(503, "날씨 비교를 하지 못했어요. 잠시 후 다시 시도해 주세요.") from None


class CachedSource:
    """One forecast call per grid in a run: neighbouring farms share a 5 km grid."""

    def __init__(self, source: PatternSource):
        self.source, self.seen = source, {}

    def upcoming(self, grid, now):
        if grid not in self.seen:
            self.seen[grid] = self.source.upcoming(grid, now)
        return self.seen[grid]


def farms_to_check(session: Session, limit: int) -> list[str]:
    """Farms with own-record alerts on that kept at least one symptom weather snapshot."""
    rows = session.execute(
        select(cases.c.farm_id)
        .join(case_weather_snapshots, case_weather_snapshots.c.case_id == cases.c.id)
        .join(farm_settings, farm_settings.c.farm_id == cases.c.farm_id)
        .where(farm_settings.c.own_record_alerts.is_(True))
        .group_by(cases.c.farm_id)
        .order_by(cases.c.farm_id)
        .limit(limit)
    ).scalars().all()
    return [str(row) for row in rows]


def check_all(engine, source: PatternSource, now: datetime,
              rules: PatternRules = DEFAULT_RULES, limit: int = 500) -> dict:
    """The daily job: compare every eligible farm once; alerts are deduplicated per case and day,
    so running twice in a day adds nothing. One farm failing does not stop the others."""
    with Session(engine) as session:
        farm_ids = farms_to_check(session, limit)
    cached = CachedSource(source)
    counts: dict[str, int] = {}
    delivered = matched_farms = failed = 0
    for farm_id in farm_ids:
        try:
            with Session(engine) as session, session.begin():
                result = check(session, farm_id, cached, now, rules)
        except SQLAlchemyError:
            failed += 1
            continue
        counts[result["status"]] = counts.get(result["status"], 0) + 1
        delivered += result["delivered"]
        matched_farms += bool(result["matches"])
    return {"rule_version": RULE_VERSION, "checked_at": now.isoformat(), "farms": len(farm_ids),
            "forecast_grids": len(cached.seen), "matched_farms": matched_farms,
            "delivered": delivered, "failed": failed, "by_status": counts}


jobs_router = APIRouter(prefix="/jobs", tags=["scheduled jobs"])


@jobs_router.post("/weather-pattern")
def weather_pattern_job(request: Request, x_job_token: str = Header(default="")):
    """Daily all-farms comparison for the scheduler. Off unless PATTERN_JOB_TOKEN is set."""
    expected = request.app.state.settings.pattern_job_token.get_secret_value()
    if not expected:
        raise HTTPException(404, "Not Found")
    if not hmac.compare_digest(x_job_token.encode(), expected.encode()):
        raise HTTPException(401, "작업 토큰이 맞지 않아요.")
    rules = PatternRules(min_gap_days=request.app.state.settings.pattern_min_gap_days)
    return check_all(request.app.state.engine, request.app.state.weather_pattern,
                     datetime.now(UTC), rules)
