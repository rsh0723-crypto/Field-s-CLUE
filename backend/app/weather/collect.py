"""Collect one release for a farm's confirmed checklist grid and update its inbox."""

import argparse
import hashlib
import json
import sys
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import insert, select, text, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.checklists import aware
from app.config import Settings
from app.database import database_engine
from app.farm_location import saved_grid
from app.forecast import ForecastError, fetch_forecast, release_time
from app.models import new_id
from app.refresh import latest_batch
from app.weather.alert_policy import DEFAULT_POLICY, RULE_VERSION, AlertPolicy, rain_groups
from app.weather.models import alerts, forecast_releases, rain_events
from app.weather.summary import KST, RAIN_TYPES, parse_forecast


def _grid(session: Session, farm_id: str) -> tuple[int, int]:
    location = saved_grid(session, farm_id)
    if location is not None:
        return location.grid_nx, location.grid_ny
    batch = latest_batch(session, farm_id)
    if batch is None:
        raise ForecastError("밭 위치를 등록하거나 격자를 확인한 점검표를 가져오세요.")
    source = batch.payload["forecast"]
    return source["nx"], source["ny"]


def _release_query(nx, ny):
    return select(forecast_releases).where(
        forecast_releases.c.grid_nx == nx, forecast_releases.c.grid_ny == ny
    )


def _release_values(response, now, nx, ny, expected_at):
    try:
        issued_at, grid, points = parse_forecast(response, now)
        if issued_at != expected_at or grid != (nx, ny):
            raise ValueError
    except (KeyError, TypeError, ValueError, OverflowError, AttributeError):
        raise ForecastError("수집한 예보의 발표 시각·격자·시간별 항목을 확인하세요.") from None
    summary = [
        {"at": when.astimezone(UTC).isoformat(), "type": values["PTY"]}
        for when, values in sorted(points.items())
    ]
    digest = hashlib.sha256(
        json.dumps(response, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()
    return {
        "id": new_id(),
        "grid_nx": nx,
        "grid_ny": ny,
        "issued_at": issued_at.astimezone(UTC),
        "fetched_at": now.astimezone(UTC),
        "payload_digest": digest,
        "summary": summary,
    }


def _event_payload(event):
    return {
        "status": event["status"],
        "start_at": aware(event["start_at"]).isoformat(),
        "end_at": aware(event["end_at"]).isoformat(),
        "rain_times": event["rain_times"],
    }


def _update_events(connection, release, now, gap):
    grid = (rain_events.c.grid_nx == release.grid_nx, rain_events.c.grid_ny == release.grid_ny)
    existing = (
        connection.execute(
            select(rain_events)
            .where(*grid, rain_events.c.end_at >= now)
            .order_by(rain_events.c.start_at, rain_events.c.id)
        )
        .mappings()
        .all()
    )
    existing = {event["id"]: dict(event) for event in existing}
    connection.execute(
        update(rain_events)
        .where(*grid, rain_events.c.status == "forecast", rain_events.c.end_at < now)
        .values(status="passed")
    )
    points = {datetime.fromisoformat(point["at"]): point["type"] for point in release.summary}
    groups = rain_groups(
        [moment for moment, kind in points.items() if moment >= now and kind in RAIN_TYPES], gap
    )
    for group in groups:
        start, end = group[0], group[-1]
        matches = [
            row
            for row in existing.values()
            if aware(row["start_at"]) <= end + gap and aware(row["end_at"]) >= start - gap
        ]
        previous = min(
            matches,
            key=lambda row: (
                not (aware(row["start_at"]) <= end and aware(row["end_at"]) >= start),
                abs(aware(row["start_at"]) - start),
                row["id"],
            ),
            default=None,
        )
        if previous is not None:
            existing.pop(previous["id"])
            prior = [
                datetime.fromisoformat(value)
                for value in previous["rain_times"]
                if datetime.fromisoformat(value) < now
                and start - datetime.fromisoformat(value) <= gap
            ]
            group = sorted(set(prior + group))
        values = {
            "start_at": group[0],
            "end_at": end,
            "last_release_id": release.id,
            "status": "forecast",
            "rain_times": [moment.isoformat() for moment in group],
        }
        if previous is None:
            connection.execute(
                insert(rain_events).values(
                    **values,
                    grid_nx=release.grid_nx,
                    grid_ny=release.grid_ny,
                    first_release_id=release.id,
                )
            )
        else:
            connection.execute(
                update(rain_events).where(rain_events.c.id == previous["id"]).values(**values)
            )
    for previous in existing.values():
        future = [
            datetime.fromisoformat(value)
            for value in previous["rain_times"]
            if datetime.fromisoformat(value) >= now
        ]
        # An absent slot is unknown. Cancel only when every remaining slot was checked.
        if future and all(moment in points for moment in future):
            connection.execute(
                update(rain_events)
                .where(rain_events.c.id == previous["id"])
                .values(status="cancelled", last_release_id=release.id)
            )


def _store_alert(connection, farm_id, kind, dedup_key, now, available, payload, event_id=None):
    row = (
        connection.execute(
            select(alerts).where(
                alerts.c.farm_id == farm_id,
                alerts.c.type == kind,
                alerts.c.dedup_key == dedup_key,
            )
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        connection.execute(
            insert(alerts).values(
                farm_id=farm_id,
                type=kind,
                basis="forecast",
                dedup_key=dedup_key,
                event_id=event_id,
                rule_version=RULE_VERSION,
                created_at=now,
                updated_at=now,
                available_at=available,
                version=1,
                official_prediction=False,
                payload=payload,
            )
        )
    elif kind == "event" and row["payload"] != payload:
        connection.execute(
            update(alerts)
            .where(alerts.c.id == row["id"])
            .values(
                payload=payload,
                updated_at=now,
                version=alerts.c.version + 1,
            )
        )


def _update_inbox(connection, farm_id, release, now, policy):
    available = policy.available_at(now).astimezone(UTC)
    points = [
        point for point in release.summary if datetime.fromisoformat(point["at"]) >= available
    ]
    if points:
        days = {}
        for point in points:
            day = datetime.fromisoformat(point["at"]).astimezone(KST).date().isoformat()
            counts = days.setdefault(day, {"date_kst": day, "forecast_points": 0, "rain_points": 0})
            counts["forecast_points"] += 1
            counts["rain_points"] += point["type"] in RAIN_TYPES
        _store_alert(
            connection,
            farm_id,
            "regional",
            available.astimezone(KST).date().isoformat(),
            now,
            available,
            {
                "issued_at": aware(release.issued_at).isoformat(),
                "first_at": points[0]["at"],
                "last_at": points[-1]["at"],
                "forecast_points": len(points),
                "days": list(days.values()),
                "rain_times": [point["at"] for point in points if point["type"] in RAIN_TYPES],
            },
        )
    existing = select(alerts.c.event_id).where(
        alerts.c.farm_id == farm_id, alerts.c.type == "event"
    )
    events = connection.execute(
        select(rain_events).where(
            rain_events.c.grid_nx == release.grid_nx,
            rain_events.c.grid_ny == release.grid_ny,
            ((rain_events.c.status == "forecast") & (rain_events.c.end_at >= available))
            | rain_events.c.id.in_(existing),
        )
    ).mappings()
    for event in list(events):
        _store_alert(
            connection,
            farm_id,
            "event",
            event["id"],
            now,
            available,
            _event_payload(event),
            event_id=event["id"],
        )
    if available <= now:
        deliverable_events = select(rain_events.c.id).where(
            rain_events.c.status == "forecast",
            rain_events.c.end_at >= now,
            rain_events.c.grid_nx == release.grid_nx,
            rain_events.c.grid_ny == release.grid_ny,
        )
        connection.execute(
            update(alerts)
            .where(
                alerts.c.farm_id == farm_id,
                alerts.c.delivered_at.is_(None),
                alerts.c.available_at <= now,
                (
                    (alerts.c.type == "regional")
                    & (alerts.c.dedup_key == now.astimezone(KST).date().isoformat())
                )
                | alerts.c.event_id.in_(deliverable_events),
            )
            .values(delivered_at=now)
        )


def collect_for_farm(
    engine, farm_id: str, key: str, now: datetime, policy: AlertPolicy = DEFAULT_POLICY
) -> str:
    now = now.astimezone(UTC)
    issued = release_time(now)
    issued_utc = issued.astimezone(UTC)
    with Session(engine) as session:
        nx, ny = _grid(session, farm_id)
        query = _release_query(nx, ny)
        cached = session.execute(query.where(forecast_releases.c.issued_at == issued_utc)).first()
    fresh = None
    if cached is None:
        if not key:
            raise ForecastError("기상청 예보 키를 서버 설정에서 확인하세요.")
        fresh = _release_values(fetch_forecast(key, nx, ny, issued), now, nx, ny, issued)

    with engine.begin() as connection:
        if connection.dialect.name == "sqlite":
            connection.exec_driver_sql("BEGIN IMMEDIATE")
        else:
            connection.execute(text("SELECT pg_advisory_xact_lock(264906, 4)"))
        with Session(bind=connection) as session:
            if _grid(session, farm_id) != (nx, ny):
                raise ForecastError("밭의 예보 격자가 변경됐습니다. 다시 실행하세요.")
        stored = connection.execute(
            query.where(forecast_releases.c.issued_at == issued_utc)
        ).first()
        if stored is None:
            connection.execute(insert(forecast_releases).values(**fresh))
        release = connection.execute(
            query.order_by(forecast_releases.c.issued_at.desc()).limit(1)
        ).one()
        _update_events(connection, release, now, policy.rain_gap)
        _update_inbox(connection, farm_id, release, now, policy)
        return release.id


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--farm-id", type=UUID, required=True)
    args = parser.parse_args()
    settings = Settings()
    engine = database_engine(settings.database_url)
    try:
        collect_for_farm(
            engine,
            str(args.farm_id),
            settings.forecast_api_key.get_secret_value().strip(),
            datetime.now(UTC),
        )
    except ForecastError as error:
        print(str(error), file=sys.stderr)
        return 1
    except SQLAlchemyError:
        print(
            "예보 보관에 실패했습니다. DB 연결과 마이그레이션 상태를 확인하세요.", file=sys.stderr
        )
        return 1
    finally:
        engine.dispose()
    print("예보 발표와 알림함을 갱신했습니다.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
