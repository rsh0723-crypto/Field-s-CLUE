"""Operator-only, repeatable synthetic fixture. No network, real diagnosis or coordinates."""

import argparse
import copy
import hashlib
import json
import sys
from datetime import UTC, date, datetime
from uuid import NAMESPACE_URL, UUID, uuid5

from sqlalchemy import delete, insert, select, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.cases.models import (
    case_action_changes,
    case_actions,
    case_candidates,
    case_confirmations,
    case_followups,
    case_observations,
    case_photos,
    cases,
)
from app.checklists import persist_generated
from app.config import Settings
from app.database import database_engine
from app.demo_registry import seed_rows
from app.knowledge.models import entities, passages, relations, sources
from app.models import Base, ChecklistBatch, ChecklistChange, ChecklistTask, Farm, FarmSoil
from app.refresh import latest_batch
from app.weather.models import alerts

SEED_KEY = "submission-v1"
SOURCE = "SRC_SYN_SUBMISSION_V1"
PASSAGE = "PASS_SYN_SUBMISSION_V1"
CROP = "CROP_SYN_SUBMISSION_V1"
CLUE = "CLUE_SYN_SUBMISSION_V1"
CANDIDATE = "CAND_SYN_SUBMISSION_V1"
ACTION = "ACTION_SYN_SUBMISSION_V1"


def identifier(label):
    return str(uuid5(NAMESPACE_URL, f"fields-clue:{SEED_KEY}:{label}"))


FARM_ID = identifier("farm")


def instant(value):
    return datetime.fromisoformat(value).replace(tzinfo=UTC)


class FixtureError(Exception):
    pass


def normalized(value):
    if isinstance(value, datetime):
        return (
            (value.replace(tzinfo=UTC) if value.tzinfo is None else value)
            .astimezone(UTC)
            .isoformat()
        )
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, dict):
        return {key: normalized(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [normalized(item) for item in value]
    return value


def encoded(value):
    return json.dumps(normalized(value), sort_keys=True, ensure_ascii=True, separators=(",", ":"))


def fingerprint(row):
    return hashlib.sha256(encoded(dict(row)).encode()).hexdigest()


def identity(table, row):
    return {column.name: row[column.name] for column in table.primary_key}


def where_key(table, key):
    if set(key) != {column.name for column in table.primary_key}:
        raise FixtureError("데모 소유권 표의 행 식별자를 확인하지 못했습니다.")
    return [table.c[name] == value for name, value in key.items()]


def track(connection, table, row):
    key = identity(table, row)
    connection.execute(
        insert(seed_rows).values(
            seed_key=SEED_KEY,
            table_name=table.name,
            row_key=encoded(key),
            entity_id=key.get("id"),
            fingerprint=fingerprint(row),
        )
    )


def add(connection, table, values):
    key = {column.name: values[column.name] for column in table.primary_key}
    if connection.execute(select(table).where(*where_key(table, key))).first() is not None:
        raise FixtureError("데모 ID와 기존 자료가 충돌했습니다. 기존 자료는 변경하지 않았습니다.")
    row = connection.execute(insert(table).values(**values).returning(table)).mappings().one()
    track(connection, table, row)


def registry(connection):
    return (
        connection.execute(select(seed_rows).where(seed_rows.c.seed_key == SEED_KEY))
        .mappings()
        .all()
    )


def verify(connection):
    rows = registry(connection)
    missing, changed = 0, 0
    for entry in rows:
        table = Base.metadata.tables.get(entry.table_name)
        if table is None:
            raise FixtureError("데모 소유권 표의 테이블을 확인하지 못했습니다.")
        row = (
            connection.execute(select(table).where(*where_key(table, json.loads(entry.row_key))))
            .mappings()
            .one_or_none()
        )
        if row is None:
            missing += 1
        elif fingerprint(row) != entry.fingerprint:
            changed += 1
    return {
        "seed_key": SEED_KEY,
        "farm_id": FARM_ID,
        "owned_rows": len(rows),
        "missing_rows": missing,
        "modified_rows": changed,
    }


def copy_references(connection, source_farm_id, now):
    if source_farm_id is None:
        return
    with Session(bind=connection) as session:
        source_farm = session.get(Farm, source_farm_id)
        if source_farm is None or source_farm.crop != "고추" or source_farm_id == FARM_ID:
            raise FixtureError("참고 자료를 가져올 기존 고추밭 ID를 확인하세요.")
        source_batch = latest_batch(session, source_farm_id)
        source_soil = session.get(FarmSoil, source_farm_id)
        if source_batch is None or source_soil is None:
            raise FixtureError("기존 밭에 점검표와 토양 자료를 먼저 준비하세요.")
        payload = copy.deepcopy(source_batch.payload)
        release = source_batch.issued_at
        if release.tzinfo is None:
            release = release.replace(tzinfo=UTC)
        soil_values = {
            "farm_id": FARM_ID,
            "region_code": source_soil.region_code,
            "region_name": source_soil.region_name,
            "drainage": copy.deepcopy(source_soil.drainage),
            "suitability": copy.deepcopy(source_soil.suitability),
            "imported_at": source_soil.imported_at,
            "version": 1,
        }
    payload["demo_reference"] = {
        "copied_from_farm_id": source_farm_id,
        "copied_at": now.isoformat(),
        "note": "기존 참고 자료의 복사본이며 새 기관 수집이 아닙니다.",
    }
    persist_generated(connection, FARM_ID, payload, release, now)
    for model in (ChecklistBatch, ChecklistTask):
        for row in connection.execute(
            select(model.__table__).where(model.__table__.c.farm_id == FARM_ID)
        ).mappings():
            track(connection, model.__table__, row)
    task_ids = select(ChecklistTask.id).where(ChecklistTask.farm_id == FARM_ID)
    for row in connection.execute(
        select(ChecklistChange.__table__).where(ChecklistChange.task_id.in_(task_ids))
    ).mappings():
        track(connection, ChecklistChange.__table__, row)
    add(connection, FarmSoil.__table__, soil_values)


def create_fixture(engine, reference_farm_id=None, now=None):
    now = now or datetime.now(UTC)
    with engine.begin() as connection:
        if connection.dialect.name == "sqlite":
            connection.exec_driver_sql("BEGIN IMMEDIATE")
        else:
            connection.execute(text("SELECT pg_advisory_xact_lock(264906, 21)"))
        if registry(connection):
            status = verify(connection)
            if status["missing_rows"]:
                raise FixtureError(
                    "일부 데모 행이 없습니다. 확인 없이 덮어쓰거나 재생성하지 않습니다."
                )
            return status | {"result": "already_exists"}
        add(
            connection,
            Farm.__table__,
            {
                "id": FARM_ID,
                "name": "고정 합성 데모 고추밭",
                "crop": "고추",
                "planted_on": date(2026, 4, 15),
                "repeat_cropping": True,
            },
        )
        add(
            connection,
            sources,
            {
                "id": SOURCE,
                "title": "합성 사례 설명용 문단 · 공식 지침 아님",
                "url": "https://example.invalid/fields-clue-synthetic-demo",
                "publisher": "밭의단서 합성 데모",
                "published_at": None,
                "collected_at": now,
                "license": "직접 작성한 합성 예시 · 농업 지침 아님",
            },
        )
        add(
            connection,
            passages,
            {
                "id": PASSAGE,
                "source_id": SOURCE,
                "ordinal": 1,
                "text": (
                    "시연을 위해 만든 관찰·후속 확인 예시입니다. "
                    "실제 병해 진단이나 방제 지침으로 사용할 수 없습니다."
                ),
                "locator": "합성 데모 문단 1",
            },
        )
        for entity_id, kind, label in (
            (CROP, "crop", "합성 작물 범위 예시"),
            (CLUE, "clue", "합성 관찰 단서"),
            (CANDIDATE, "candidate", "합성 후보 A · 실제 병명 아님"),
            (ACTION, "action", "합성 후속 확인 항목"),
        ):
            add(
                connection,
                entities,
                {
                    "id": entity_id,
                    "kind": kind,
                    "label": label,
                    "description": "합성 화면 시연용이며 실제 판단·학습·평가에 사용하지 않습니다.",
                    "version": 1,
                },
            )
        for relation_id, relation, target, polarity in (
            ("REL_SYN_CLUE_V1", "has_clue", CLUE, "support"),
            ("REL_SYN_ACTION_V1", "treated_by", ACTION, None),
        ):
            add(
                connection,
                relations,
                {
                    "id": relation_id,
                    "subject_id": CANDIDATE,
                    "relation": relation,
                    "object_id": target,
                    "polarity": polarity,
                    "strength": None,
                    "scope_crop_id": CROP,
                    "passage_id": PASSAGE,
                    "review_status": "draft",
                    "reviewed_by": None,
                    "reviewed_at": None,
                    "version": 1,
                },
            )
        for season, recorded, status in (
            ("2025", date(2025, 7, 8), "done"),
            ("2026", date(2026, 11, 20), "later"),
        ):
            record_id, case_id = identifier(f"record-{season}"), identifier(f"case-{season}")
            at = datetime.combine(recorded, datetime.min.time(), UTC)
            add(
                connection,
                Base.metadata.tables["records"],
                {
                    "id": record_id,
                    "farm_id": FARM_ID,
                    "recorded_on": recorded,
                    "kind": "other",
                    "notes": (
                        f"{season}년 합성 시연 기록입니다. "
                        "실제 농장 작업이나 현장 진단 결과가 아닙니다."
                    ),
                    "status": status,
                    "version": 1,
                },
            )
            add(
                connection,
                Base.metadata.tables["status_changes"],
                {
                    "id": identifier(f"record-change-{season}"),
                    "record_id": record_id,
                    "status": status,
                    "version": 1,
                    "changed_at": at,
                },
            )
            add(
                connection,
                cases,
                {
                    "id": case_id,
                    "farm_id": FARM_ID,
                    "season": season,
                    "opened_at": at,
                    "status": "closed" if season == "2025" else "open",
                    "rule_version": "synthetic-fixture-v1",
                    "kb_version": "synthetic-fixture-v1",
                },
            )
            add(
                connection,
                case_observations,
                {
                    "id": identifier(f"observation-{season}"),
                    "case_id": case_id,
                    "clue_id": CLUE,
                    "state": "unknown",
                    "source": "farmer",
                    "photo_id": None,
                },
            )
            add(
                connection,
                case_candidates,
                {
                    "case_id": case_id,
                    "candidate_id": CANDIDATE,
                    "rank": 1,
                    "decision": "held",
                    "gate_reason": "합성 후보이며 실제 병해 판단이 아닙니다.",
                },
            )
            action_status = "done" if season == "2025" else "later"
            add(
                connection,
                case_actions,
                {
                    "case_id": case_id,
                    "action_id": ACTION,
                    "status": action_status,
                    "version": 1,
                },
            )
            add(
                connection,
                case_action_changes,
                {
                    "case_id": case_id,
                    "action_id": ACTION,
                    "version": 1,
                    "status": action_status,
                    "changed_at": at,
                },
            )
            add(
                connection,
                case_followups,
                {
                    "id": identifier(f"followup-{season}"),
                    "case_id": case_id,
                    "observed_at": at,
                    "outcome": "합성 경과 예시",
                    "note": "실제 현장 경과가 아닌 화면 시연용 기록입니다.",
                },
            )
        add(
            connection,
            case_confirmations,
            {
                "id": identifier("confirmation"),
                "case_id": identifier("case-2025"),
                "candidate_id": CANDIDATE,
                "grade": "lab",
                "confirmed_at": instant("2025-07-09"),
                "note": "합성 외부 확인 예시입니다. 실제 기관 검사·확인 기록이 아닙니다.",
            },
        )
        at = instant("2026-11-20T02:00:00")
        add(
            connection,
            alerts,
            {
                "id": identifier("alert"),
                "farm_id": FARM_ID,
                "type": "farm",
                "basis": "own_record",
                "event_id": None,
                "dedup_key": "synthetic-fixture-v1",
                "rule_version": "synthetic-v1",
                "created_at": at,
                "updated_at": at,
                "available_at": at,
                "delivered_at": at,
                "response": None,
                "version": 1,
                "official_prediction": False,
                "payload": {
                    "case_id": identifier("case-2026"),
                    "title": "합성 데모 알림",
                    "message": "화면 시연용 알림이며 실제 위험이나 공식 예측이 아닙니다.",
                },
            },
        )
        copy_references(connection, reference_farm_id, now)
        return verify(connection) | {"result": "created"}


def delete_fixture(engine):
    try:
        with engine.begin() as connection:
            if connection.dialect.name == "sqlite":
                connection.exec_driver_sql("BEGIN IMMEDIATE")
            else:
                connection.execute(text("SELECT pg_advisory_xact_lock(264906, 21)"))
            status = verify(connection)
            if status["missing_rows"] or status["modified_rows"]:
                raise FixtureError(
                    "데모 행이 변경되었거나 없습니다. 자료 보존을 위해 삭제하지 않습니다."
                )
            entries = registry(connection)
            owned = {(e.table_name, e.row_key) for e in entries}
            entity_ids = [e.entity_id for e in entries if e.table_name == "kb_entities"]
            for table, column in (
                (case_observations, case_observations.c.clue_id),
                (case_candidates, case_candidates.c.candidate_id),
                (case_confirmations, case_confirmations.c.candidate_id),
                (case_actions, case_actions.c.action_id),
                (case_photos, case_photos.c.part_entity_id),
            ):
                for row in connection.execute(
                    select(table).where(column.in_(entity_ids))
                ).mappings():
                    if (table.name, encoded(identity(table, row))) not in owned:
                        raise FixtureError("다른 자료가 데모 항목을 참조해 삭제하지 않습니다.")
            case_ids = {e.entity_id for e in entries if e.table_name == "cases"}
            for row in connection.execute(select(alerts)).mappings():
                if (
                    row["payload"].get("case_id") in case_ids
                    and (alerts.name, encoded(identity(alerts, row))) not in owned
                ):
                    raise FixtureError("다른 알림이 데모 사례를 참조해 삭제하지 않습니다.")
            by_table = {}
            for entry in entries:
                by_table.setdefault(entry.table_name, []).append(json.loads(entry.row_key))
            for table in reversed(Base.metadata.sorted_tables):
                for key in by_table.get(table.name, []):
                    connection.execute(delete(table).where(*where_key(table, key)))
            connection.execute(delete(seed_rows).where(seed_rows.c.seed_key == SEED_KEY))
            return status | {"result": "deleted"}
    except IntegrityError:
        raise FixtureError(
            "추가 사용자 자료가 연결되어 삭제를 중단했습니다. 모든 자료를 유지합니다."
        ) from None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("create", "check", "delete"))
    parser.add_argument("--reference-farm-id", type=UUID)
    args = parser.parse_args(argv)
    engine = None
    try:
        engine = database_engine(Settings().database_url)
        if args.action == "create":
            result = create_fixture(
                engine, str(args.reference_farm_id) if args.reference_farm_id else None
            )
        elif args.action == "delete":
            result = delete_fixture(engine)
        else:
            with engine.connect() as connection:
                result = verify(connection)
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except FixtureError as error:
        print(str(error), file=sys.stderr)
        return 1
    except (SQLAlchemyError, ValueError):
        print(
            "고정 데모를 처리하지 못했습니다. DB 마이그레이션과 상태를 확인하세요.", file=sys.stderr
        )
        return 1
    finally:
        if engine is not None:
            engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
