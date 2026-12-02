"""Draft differential relations that cite already-loaded official passages, and their review.

Unlike `import_csv`, a row here does not carry passage text: it points at a passage already
loaded with `official_passages`, from a non-retired source of the same crop and disease.
Every row loads as `draft`. A person reads the relation next to its passage (`show`) and marks
it reviewed (`review --reviewer`). Changing a reviewed row sends it back to draft.
"""

import argparse
import csv
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select, update
from sqlalchemy.exc import SQLAlchemyError

from app.config import Settings
from app.database import database_engine
from app.demo_registry import is_seeded
from app.knowledge.import_csv import OBJECT_KINDS
from app.knowledge.models import entities, passages, reference_sources, relations, sources

Identifier = Annotated[str, Field(pattern=r"^[A-Za-z0-9_.-]{1,80}$")]
Label = Annotated[str, Field(min_length=1, max_length=160)]
COLUMNS = (
    "relation_id", "subject_id", "subject_label", "relation", "object_id", "object_kind",
    "object_label", "crop_id", "crop_label", "polarity", "passage_id", "note",
)


class DraftError(ValueError):
    """Operator-safe message."""


class Row(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    relation_id: Identifier
    subject_id: Identifier
    subject_label: Label
    relation: Literal["applies_to", "has_clue", "distinguished_by", "treated_by", "risk_condition"]
    object_id: Identifier
    object_kind: Literal["crop", "part", "clue", "question", "action"]
    object_label: Label
    crop_id: Identifier
    crop_label: Label
    polarity: Literal["support", "counter", "exclude"] | None
    passage_id: Identifier
    note: Annotated[str, Field(max_length=300)] | None


def read_rows(path: Path) -> list[Row]:
    try:
        with path.open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream, strict=True)
            if tuple(reader.fieldnames or ()) != COLUMNS:
                raise DraftError("관계 CSV 열이 계약과 다릅니다: " + ",".join(COLUMNS))
            rows, seen = [], set()
            for raw in reader:
                try:
                    row = Row.model_validate({k: (v.strip() or None) for k, v in raw.items()})
                except ValidationError as error:
                    fields = ", ".join(str(item["loc"][0]) for item in error.errors())
                    message = f"CSV {reader.line_num}행 값이 잘못되었습니다. 열: {fields}"
                    raise DraftError(message) from None
                if row.relation_id in seen:
                    raise DraftError(f"CSV {reader.line_num}행 관계 ID가 중복됩니다.")
                if row.object_kind not in OBJECT_KINDS[row.relation]:
                    raise DraftError(f"CSV {reader.line_num}행 목적어 종류가 관계와 맞지 않습니다.")
                if row.relation == "has_clue" and row.polarity is None:
                    raise DraftError(f"CSV {reader.line_num}행 has_clue에 polarity가 필요합니다.")
                seen.add(row.relation_id)
                rows.append(row)
    except (OSError, csv.Error):
        raise DraftError("관계 CSV를 읽지 못했습니다.") from None
    if not rows:
        raise DraftError("관계 CSV가 비어 있습니다.")
    return rows


def _check_passage(connection, row: Row) -> None:
    found = connection.execute(
        select(
            reference_sources.c.crop, reference_sources.c.topic, reference_sources.c.retired_at
        )
        .select_from(passages)
        .join(sources, sources.c.id == passages.c.source_id)
        .join(reference_sources, reference_sources.c.source_id == sources.c.id)
        .where(passages.c.id == row.passage_id)
    ).first()
    if found is None or is_seeded(connection, "kb_passages", row.passage_id):
        raise DraftError(f"{row.relation_id}: 적재된 공식 원문 문단이 아닙니다({row.passage_id}).")
    if found.retired_at is not None:
        raise DraftError(f"{row.relation_id}: 대체된 출처의 문단입니다({row.passage_id}).")
    if found.crop != row.crop_label or found.topic != row.subject_label:
        raise DraftError(
            f"{row.relation_id}: 문단의 범위({found.crop}·{found.topic})가 "
            f"관계({row.crop_label}·{row.subject_label})와 다릅니다."
        )


def _ensure_entity(connection, entity_id: str, kind: str, label: str) -> None:
    current = connection.execute(
        select(entities.c.kind, entities.c.label).where(entities.c.id == entity_id)
    ).first()
    if current is None:
        connection.execute(entities.insert().values(
            id=entity_id, kind=kind, label=label, description="", version=1,
        ))
    elif (current.kind, current.label) != (kind, label):
        raise DraftError(f"엔터티 {entity_id}가 이미 다른 종류·이름으로 있습니다. 새 ID를 쓰세요.")


def load(engine, path: Path) -> dict:
    rows = read_rows(path)
    counts = {"new": 0, "unchanged": 0, "back_to_draft": 0}
    with engine.begin() as connection:
        for row in rows:
            _check_passage(connection, row)
            for entity_id, kind, label in (
                (row.subject_id, "candidate", row.subject_label),
                (row.object_id, row.object_kind, row.object_label),
                (row.crop_id, "crop", row.crop_label),
            ):
                _ensure_entity(connection, entity_id, kind, label)
            values = {
                "subject_id": row.subject_id, "relation": row.relation,
                "object_id": row.object_id,
                "polarity": row.polarity, "strength": None, "scope_crop_id": row.crop_id,
                "passage_id": row.passage_id,
            }
            current = connection.execute(
                select(relations).where(relations.c.id == row.relation_id)
            ).mappings().first()
            if current is None:
                connection.execute(relations.insert().values(
                    id=row.relation_id, review_status="draft", version=1, **values,
                ))
                counts["new"] += 1
            elif all(current[key] == value for key, value in values.items()):
                counts["unchanged"] += 1
            else:
                connection.execute(
                    update(relations).where(relations.c.id == row.relation_id).values(
                        **values, review_status="draft", reviewed_by=None, reviewed_at=None,
                        version=current["version"] + 1,
                    )
                )
                counts["back_to_draft"] += 1
    return counts


def show(connection, status: str | None = None, topic: str | None = None) -> list[dict]:
    subject = entities.alias("subject")
    target = entities.alias("target")
    statement = (
        select(
            relations.c.id, relations.c.relation, relations.c.polarity, relations.c.review_status,
            relations.c.reviewed_by, subject.c.label.label("subject"),
            target.c.label.label("target"),
            target.c.kind.label("target_kind"), passages.c.id.label("passage_id"),
            passages.c.locator, passages.c.text,
        )
        .join(subject, subject.c.id == relations.c.subject_id)
        .join(target, target.c.id == relations.c.object_id)
        .join(passages, passages.c.id == relations.c.passage_id)
        .join(reference_sources, reference_sources.c.source_id == passages.c.source_id)
        .order_by(relations.c.id)
    )
    if status:
        statement = statement.where(relations.c.review_status == status)
    if topic:
        statement = statement.where(subject.c.label == topic)
    return [dict(row) for row in connection.execute(statement).mappings()]


def drafts_of(engine, topic: str) -> list[str]:
    """Draft relation ids of one disease, the same rows `show --status draft --topic` lists."""
    with engine.connect() as connection:
        return [item["id"] for item in show(connection, "draft", topic)]


def review(engine, relation_ids: list[str], reviewer: str, now: datetime | None = None) -> dict:
    reviewer = reviewer.strip()
    if not 1 <= len(reviewer) <= 80:
        raise DraftError("검토자 표시를 1~80자로 적어 주세요(예: 운영자(원문 대조)).")
    done, skipped = [], []
    with engine.begin() as connection:
        for relation_id in relation_ids:
            row = connection.execute(
                select(relations.c.review_status, relations.c.passage_id)
                .where(relations.c.id == relation_id)
            ).first()
            if row is None:
                raise DraftError(f"관계 {relation_id}를 찾지 못했습니다.")
            if row.review_status != "draft" or row.passage_id is None:
                skipped.append(relation_id)
                continue
            connection.execute(update(relations).where(relations.c.id == relation_id).values(
                review_status="reviewed", reviewed_by=reviewer,
                reviewed_at=now or datetime.now(UTC),
            ))
            done.append(relation_id)
    return {"reviewed": done, "skipped": skipped}


def withdraw(engine, relation_ids: list[str]) -> dict:
    with engine.begin() as connection:
        changed = connection.execute(
            update(relations).where(relations.c.id.in_(relation_ids)).values(review_status="retired")
        ).rowcount
    return {"retired": changed}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    loader = commands.add_parser("load", help="관계 초안 CSV 적재(모두 draft)")
    loader.add_argument("path", type=Path)
    viewer = commands.add_parser("show", help="관계와 근거 문단을 나란히 보기")
    viewer.add_argument("--status", choices=["draft", "reviewed", "retired"])
    viewer.add_argument("--topic", help="병 이름(예: 흰가루병)으로 좁히기")
    reviewer = commands.add_parser("review", help="원문과 대조한 관계를 검토 완료로 표시")
    reviewer.add_argument("relation_ids", nargs="*")
    reviewer.add_argument(
        "--topic", help="ID 대신: 이 병의 draft 관계 전부(먼저 show --status draft --topic)"
    )
    reviewer.add_argument("--reviewer", required=True)
    retire = commands.add_parser("withdraw", help="관계를 판단에서 빼기(retired)")
    retire.add_argument("relation_ids", nargs="+")
    args = parser.parse_args(argv)
    engine = database_engine(Settings().database_url)
    try:
        if args.command == "load":
            print(load(engine, args.path))
        elif args.command == "show":
            with engine.connect() as connection:
                for item in show(connection, args.status, args.topic):
                    sign = f"({item['polarity']})" if item["polarity"] else ""
                    print(f"[{item['review_status']}] {item['id']}")
                    print(f"  {item['subject']} —{item['relation']}{sign}→ {item['target']}")
                    print(f"  근거 {item['passage_id']} · {item['locator']}")
                    print(f"  \"{item['text']}\"")
                    if item["target_kind"] == "action":
                        print("  조치는 검토 후 classify_action으로 general/pesticide 분류가 "
                              "필요해요.")
        elif args.command == "review":
            if bool(args.relation_ids) == bool(args.topic):
                raise DraftError("관계 ID들 또는 --topic 중 하나만 적어 주세요.")
            ids = args.relation_ids or drafts_of(engine, args.topic)
            if not ids:
                raise DraftError(f"'{args.topic}'의 draft 관계가 없습니다.")
            print(review(engine, ids, args.reviewer))
        else:
            print(withdraw(engine, args.relation_ids))
    except DraftError as error:
        print(str(error), file=sys.stderr)
        return 1
    except (OSError, SQLAlchemyError):
        print("실패했습니다. 마이그레이션과 DB 연결을 확인하세요.", file=sys.stderr)
        return 1
    finally:
        engine.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
