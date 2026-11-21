"""Generate farm case reminders without fetching weather or calling a model."""

import argparse
import sys
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import case, func, select, update
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import SQLAlchemyError

from app.cases.models import case_actions, case_confirmations, cases
from app.config import Settings
from app.database import database_engine
from app.demo_registry import is_seeded, seeded
from app.models import Farm
from app.weather.alert_policy import DEFAULT_POLICY, AlertPolicy
from app.weather.models import alerts, farm_settings

RULE_VERSION = "case-alerts-1"
EXTERNAL_GRADES = ("extension_center", "lab")


def lock_farm(connection, farm_id: str) -> None:
    query = select(Farm.id).where(Farm.id == farm_id)
    if connection.dialect.name == "sqlite":
        connection.exec_driver_sql("BEGIN IMMEDIATE")
    else:
        query = query.with_for_update()
    if connection.scalar(query) is None:
        raise LookupError("밭을 찾을 수 없습니다.")


def own_records_enabled(connection, farm_id: str) -> bool:
    return bool(
        connection.scalar(
            select(farm_settings.c.own_record_alerts).where(farm_settings.c.farm_id == farm_id)
        )
    )


def prioritize_actions(
    connection,
    farm_id: str,
    previous_season: str,
    action_ids: list[str],
) -> list[str]:
    if is_seeded(connection, "farms", farm_id):
        return list(action_ids)
    confirmed = select(case_confirmations.c.case_id).where(
        case_confirmations.c.grade.in_(EXTERNAL_GRADES),
        ~seeded("case_confirmations", case_confirmations.c.id),
        ~seeded("kb_entities", case_confirmations.c.candidate_id),
    )
    eligible = connection.scalars(
        select(case_actions.c.action_id)
        .join(cases, cases.c.id == case_actions.c.case_id)
        .where(
            cases.c.farm_id == farm_id,
            cases.c.season == previous_season,
            cases.c.id.in_(confirmed),
            ~seeded("cases", cases.c.id),
            case_actions.c.action_id.in_(action_ids),
            ~seeded("kb_entities", case_actions.c.action_id),
        )
        .distinct()
    )
    priority_ids = set(eligible)
    return sorted(action_ids, key=lambda action_id: action_id not in priority_ids)


def count_evaluable_alerts(connection, farm_id: str) -> int:
    """Count delivered alerts that are eligible for downstream evaluation."""
    if is_seeded(connection, "farms", farm_id):
        return 0
    return connection.scalar(
        select(func.count())
        .select_from(alerts)
        .where(
            alerts.c.farm_id == farm_id,
            alerts.c.delivered_at.is_not(None),
            alerts.c.basis.in_(("forecast", "confirmed_case")),
            ~seeded("alerts", alerts.c.id),
            ~seeded("cases", alerts.c.payload["case_id"].as_string()),
        )
    )


def generate_farm_alerts(
    engine,
    farm_id: str,
    now: datetime,
    policy: AlertPolicy = DEFAULT_POLICY,
) -> int:
    """Generate at most one reminder per case and return the number newly delivered."""
    now = now.astimezone(UTC)
    available = policy.available_at(now).astimezone(UTC)
    with engine.begin() as connection:
        lock_farm(connection, farm_id)
        if is_seeded(connection, "farms", farm_id):
            return 0
        make_insert = sqlite_insert if connection.dialect.name == "sqlite" else postgres_insert
        opted_in = own_records_enabled(connection, farm_id)
        grades = (*EXTERNAL_GRADES, "farmer") if opted_in else EXTERNAL_GRADES
        eligible = connection.execute(
            select(
                cases.c.id,
                func.max(case((case_confirmations.c.grade.in_(EXTERNAL_GRADES), 1), else_=0)),
            )
            .join(case_confirmations, cases.c.id == case_confirmations.c.case_id)
            .where(
                cases.c.farm_id == farm_id,
                ~seeded("cases", cases.c.id),
                case_confirmations.c.grade.in_(grades),
                case_confirmations.c.confirmed_at <= now,
                ~seeded("case_confirmations", case_confirmations.c.id),
                ~seeded("kb_entities", case_confirmations.c.candidate_id),
            )
            .group_by(cases.c.id)
            .order_by(cases.c.id)
        )
        for case_id, has_external_confirmation in eligible:
            basis = "confirmed_case" if has_external_confirmation else "own_record"
            payload = {
                "case_id": case_id,
                "title": "우리 밭 확인 사례" if has_external_confirmation else "내 기록 기반",
                "message": "이 밭에 저장한 사례 기록을 확인해 주세요.",
            }
            statement = make_insert(alerts).values(
                farm_id=farm_id,
                type="farm",
                basis=basis,
                dedup_key=f"case:{case_id}",
                rule_version=RULE_VERSION,
                created_at=now,
                updated_at=now,
                available_at=available,
                version=1,
                official_prediction=False,
                payload=payload,
            )
            conflict_key = ["farm_id", "type", "dedup_key"]
            if has_external_confirmation:
                # External evidence can replace provenance only before the alert is delivered.
                statement = statement.on_conflict_do_update(
                    index_elements=conflict_key,
                    set_={
                        "basis": basis,
                        "payload": payload,
                        "updated_at": now,
                        "version": alerts.c.version + 1,
                    },
                    where=(alerts.c.basis == "own_record") & alerts.c.delivered_at.is_(None),
                )
            else:
                statement = statement.on_conflict_do_nothing(index_elements=conflict_key)
            connection.execute(statement)

        if available > now:
            return 0
        deliverable_bases = ("confirmed_case", "own_record") if opted_in else ("confirmed_case",)
        result = connection.execute(
            update(alerts)
            .where(
                alerts.c.farm_id == farm_id,
                alerts.c.type == "farm",
                alerts.c.basis.in_(deliverable_bases),
                alerts.c.delivered_at.is_(None),
                alerts.c.available_at <= now,
            )
            .values(delivered_at=now)
        )
        return result.rowcount


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--farm-id", type=UUID, required=True)
    args = parser.parse_args()
    engine = database_engine(Settings().database_url)
    try:
        delivered = generate_farm_alerts(engine, str(args.farm_id), datetime.now(UTC))
    except LookupError as error:
        print(str(error), file=sys.stderr)
        return 1
    except SQLAlchemyError:
        print("알림을 생성하지 못했습니다. DB 상태를 확인하세요.", file=sys.stderr)
        return 1
    finally:
        engine.dispose()
    print(f"우리 밭 알림 {delivered}건을 알림함에 표시했습니다.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
