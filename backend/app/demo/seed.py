"""Create/remove one fixed synthetic demo, without external services or migrations."""

import argparse
import json
import sys
from datetime import UTC, date, datetime
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import and_, delete, insert, select
from sqlalchemy.exc import SQLAlchemyError

from app.cases.models import (
    case_action_changes,
    case_actions,
    case_candidates,
    case_confirmations,
    case_observations,
    cases,
)
from app.config import Settings
from app.database import database_engine
from app.demo.models import demo_seed_rows
from app.models import Farm, Record, StatusChange
from app.weather.models import alerts

SEED = "synthetic-demo-v1"
TABLES = (
    Farm.__table__,
    Record.__table__,
    StatusChange.__table__,
    cases,
    case_observations,
    case_candidates,
    case_confirmations,
    case_actions,
    case_action_changes,
    alerts,
)


def demo_id(label: str) -> str:
    return str(uuid5(NAMESPACE_URL, f"fields-clue/{SEED}/{label}"))


FARM_ID = demo_id("farm")


def rows():
    """Fixed seasons deliberately do not move when this command is rerun."""
    yield (
        Farm.__table__,
        dict(
            id=FARM_ID,
            name="합성 데모 밭 (실농가 아님)",
            crop="고추",
            planted_on=date(2026, 5, 1),
            repeat_cropping=True,
        ),
    )
    for year, grade in ((2025, "extension_center"), (2026, "lab")):
        moment = datetime(year, 7, 1, 3, tzinfo=UTC)
        record_id, case_id = demo_id(f"record-{year}"), demo_id(f"case-{year}")
        yield (
            Record.__table__,
            dict(
                id=record_id,
                farm_id=FARM_ID,
                recorded_on=moment.date(),
                kind="symptom",
                notes=f"[합성 데모] {year}년 증상 관찰 연습. 실제 진단 기록이 아닙니다.",
                status="done",
                version=1,
            ),
        )
        yield (
            StatusChange.__table__,
            dict(
                id=demo_id(f"status-{year}"),
                record_id=record_id,
                status="done",
                version=1,
                changed_at=moment,
            ),
        )
        yield (
            cases,
            dict(
                id=case_id,
                farm_id=FARM_ID,
                season=f"SYN_{year}",
                opened_at=moment,
                status="SYN_OPEN",
                rule_version="synthetic-demo-v1",
                kb_version=None,
            ),
        )
        yield (
            case_observations,
            dict(
                id=demo_id(f"observation-{year}"),
                case_id=case_id,
                clue_id="CLUE_SYN_DEMO",
                state="unknown",
                source="farmer",
                photo_id=None,
            ),
        )
        yield (
            case_candidates,
            dict(
                case_id=case_id,
                candidate_id="CAND_SYN_DEMO",
                rank=1,
                decision="held",
                gate_reason="합성 데모: 관측 미확인, 진단 아님",
            ),
        )
        yield (
            case_confirmations,
            dict(
                id=demo_id(f"confirmation-{year}"),
                case_id=case_id,
                candidate_id="CAND_SYN_DEMO",
                grade=grade,
                confirmed_at=moment,
                note="[합성 데모] 외부 확인 등급 표시용 가상 기록. 평가·학습 제외.",
            ),
        )
        yield (
            case_actions,
            dict(
                case_id=case_id,
                action_id="ACTION_SYN_DEMO",
                status="later",
                version=1,
            ),
        )
        yield (
            case_action_changes,
            dict(
                case_id=case_id,
                action_id="ACTION_SYN_DEMO",
                status="later",
                version=1,
                changed_at=moment,
            ),
        )
        yield (
            alerts,
            dict(
                id=demo_id(f"alert-{year}"),
                farm_id=FARM_ID,
                type="farm",
                basis="confirmed_case",
                dedup_key=f"demo:{year}",
                rule_version=SEED,
                created_at=moment,
                updated_at=moment,
                available_at=moment,
                delivered_at=moment,
                version=1,
                official_prediction=False,
                payload={
                    "case_id": case_id,
                    "title": "합성 데모 알림",
                    "message": "가상 사례 표시 연습입니다. 공식 예측 아님. 실제 확인 아님.",
                    "synthetic": True,
                },
            ),
        )


def identity(table, values):
    primary_key = {col.name: values[col.name] for col in table.primary_key}
    row_key = (
        str(next(iter(primary_key.values())))
        if len(primary_key) == 1
        else json.dumps(primary_key, sort_keys=True, separators=(",", ":"))
    )
    return primary_key, row_key


def predicate(table, primary_key):
    if set(primary_key) != {col.name for col in table.primary_key}:
        raise ValueError("시드 등록 키가 올바르지 않습니다. 삭제하지 않았습니다.")
    return and_(*(table.c[key] == value for key, value in primary_key.items()))


def seed_demo(engine) -> int:
    created = 0
    with engine.begin() as connection:
        if connection.dialect.name == "sqlite":
            connection.exec_driver_sql("BEGIN IMMEDIATE")
        for table, values in rows():
            primary_key, row_key = identity(table, values)
            owner = connection.scalar(
                select(demo_seed_rows.c.seed).where(
                    demo_seed_rows.c.table_name == table.name,
                    demo_seed_rows.c.row_key == row_key,
                )
            )
            exists = connection.execute(select(table).where(predicate(table, primary_key))).first()
            if owner == SEED and exists is not None:
                continue  # Preserve user responses on repeated runs.
            if owner is not None or exists is not None:
                raise ValueError("시드 ID 또는 등록 정보가 충돌합니다. 기존 데이터는 보존됩니다.")
            connection.execute(insert(table).values(**values))
            connection.execute(
                insert(demo_seed_rows).values(
                    table_name=table.name,
                    row_key=row_key,
                    seed=SEED,
                    primary_key=primary_key,
                )
            )
            created += 1
    return created


def remove_demo(engine) -> int:
    removed = 0
    with engine.begin() as connection:
        if connection.dialect.name == "sqlite":
            connection.exec_driver_sql("BEGIN IMMEDIATE")
        owned = (
            connection.execute(
                select(demo_seed_rows).where(
                    demo_seed_rows.c.seed == SEED,
                )
            )
            .mappings()
            .all()
        )
        # Validate against the fixed manifest; registry text is never executable SQL.
        manifest = {
            (table.name, identity(table, values)[1]): identity(table, values)[0]
            for table, values in rows()
        }
        for row in owned:
            if manifest.get((row["table_name"], row["row_key"])) != row["primary_key"]:
                raise ValueError("알 수 없는 시드 등록 정보입니다. 삭제하지 않았습니다.")
        for table in reversed(TABLES):
            for row in owned:
                if row["table_name"] == table.name:
                    result = connection.execute(
                        delete(table).where(
                            predicate(table, row["primary_key"]),
                        )
                    )
                    removed += result.rowcount
        # FK violations roll back ALL deletes, including the registry.
        connection.execute(delete(demo_seed_rows).where(demo_seed_rows.c.seed == SEED))
    return removed


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("create", "delete"))
    args = parser.parse_args(argv)
    engine = database_engine(Settings().database_url)
    try:
        count = seed_demo(engine) if args.action == "create" else remove_demo(engine)
    except ValueError as error:
        print(str(error), file=sys.stderr)
        return 1
    except SQLAlchemyError:
        print(
            "처리하지 못했습니다. 마이그레이션·시드 연결 기록·동시 실행을 확인하세요. "
            "이번 변경은 모두 취소했습니다.",
            file=sys.stderr,
        )
        return 1
    finally:
        engine.dispose()
    print(
        json.dumps(
            {"synthetic": True, "action": args.action, "rows": count, "farm_id": FARM_ID},
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
