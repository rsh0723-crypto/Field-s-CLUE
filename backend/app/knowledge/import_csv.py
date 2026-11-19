"""Import a UTF-8 differential table as an atomic batch of draft relations."""

import argparse
import csv
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, Field, HttpUrl, ValidationError
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import SQLAlchemyError

from app.config import Settings
from app.database import database_engine
from app.knowledge.models import entities, passages, relations, sources

Identifier = Annotated[str, Field(pattern=r"^[A-Za-z0-9_.-]{1,80}$")]
Label = Annotated[str, Field(min_length=1, max_length=160)]
PositiveInteger = Annotated[int, Field(gt=0, le=2147483647)]
ObjectKind = Literal["crop", "part", "clue", "candidate", "question", "action"]
RelationKind = Literal["applies_to", "has_clue", "distinguished_by", "treated_by", "risk_condition"]
OBJECT_KINDS = {
    "applies_to": {"crop", "part"},
    "has_clue": {"clue"},
    "distinguished_by": {"question"},
    "treated_by": {"action"},
    "risk_condition": {"clue"},
}
SOURCE_COLUMNS = (
    "source_id",
    "source_title",
    "source_url",
    "publisher",
    "license",
    "passage_id",
    "ordinal",
    "passage_text",
    "locator",
)


class Row(BaseModel):
    relation_id: Identifier
    candidate_id: Identifier
    candidate_label: Label
    relation: RelationKind
    object_id: Identifier
    object_kind: ObjectKind
    object_label: Label
    crop_id: Identifier
    crop_label: Label
    polarity: Literal["support", "counter", "exclude"] | None
    strength: PositiveInteger | None
    source_id: Identifier | None
    source_title: Annotated[str, Field(max_length=240)] | None
    source_url: HttpUrl | None
    publisher: Label | None
    license: Label | None
    passage_id: Identifier | None
    ordinal: PositiveInteger | None
    passage_text: str | None
    locator: Annotated[str, Field(max_length=240)] | None


def read_rows(path: Path) -> list[Row]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        header = reader.fieldnames or []
        if len(header) != len(Row.model_fields) or set(header) != set(Row.model_fields):
            raise ValueError("CSV 열 이름이 입력 계약과 일치하지 않습니다.")
        rows = []
        relation_ids = set()
        for raw in reader:
            try:
                if None in raw or None in raw.values():
                    raise ValueError("열 개수가 헤더와 다릅니다.")
                row = Row.model_validate({key: value.strip() or None for key, value in raw.items()})
            except ValidationError as error:
                fields = ", ".join(str(item["loc"][0]) for item in error.errors())
                message = f"CSV {reader.line_num}행의 값이 잘못되었습니다. 열: {fields}"
                raise ValueError(message) from None
            if row.relation_id in relation_ids:
                raise ValueError(f"CSV {reader.line_num}행의 관계 ID가 중복됩니다.")
            if row.object_kind not in OBJECT_KINDS[row.relation]:
                raise ValueError(f"CSV {reader.line_num}행의 목적어 종류가 관계와 맞지 않습니다.")
            if row.relation == "has_clue" and row.polarity is None:
                raise ValueError(f"CSV {reader.line_num}행의 has_clue에 polarity가 필요합니다.")
            source_fields = [getattr(row, column) is not None for column in SOURCE_COLUMNS]
            if not all(source_fields) and (any(source_fields) or row.relation == "risk_condition"):
                raise ValueError(f"CSV {reader.line_num}행의 출처·문단 정보가 불완전합니다.")
            if row.source_url and (row.source_url.username or row.source_url.password):
                raise ValueError(f"CSV {reader.line_num}행의 출처 URL에 인증정보가 있습니다.")
            relation_ids.add(row.relation_id)
            rows.append(row)
        if not rows:
            raise ValueError("CSV에 가져올 관계가 없습니다.")
        return rows


def register(records: dict, record: dict) -> None:
    key = record["id"]
    if records.setdefault(key, record) != record:
        raise ValueError("같은 ID의 정의가 CSV 안에서 일치하지 않습니다.")


def import_csv(engine, path: Path) -> int:
    rows = read_rows(path)
    source_records, passage_records, entity_records = {}, {}, {}
    for row in rows:
        for entity_id, kind, label in (
            (row.candidate_id, "candidate", row.candidate_label),
            (row.object_id, row.object_kind, row.object_label),
            (row.crop_id, "crop", row.crop_label),
        ):
            register(entity_records, {"id": entity_id, "kind": kind, "label": label})
        if row.source_id:
            register(
                source_records,
                {
                    "id": row.source_id,
                    "title": row.source_title,
                    "url": str(row.source_url),
                    "publisher": row.publisher,
                    "license": row.license,
                },
            )
            register(
                passage_records,
                {
                    "id": row.passage_id,
                    "source_id": row.source_id,
                    "ordinal": row.ordinal,
                    "text": row.passage_text,
                    "locator": row.locator,
                },
            )

    insert = {"sqlite": sqlite_insert, "postgresql": postgres_insert}[engine.dialect.name]
    with engine.begin() as connection:
        for table, records in ((sources, source_records), (passages, passage_records)):
            for key, record in sorted(records.items()):
                extra = {"collected_at": datetime.now(UTC)} if table is sources else {}
                stmt = insert(table).values(**record, **extra)
                connection.execute(stmt.on_conflict_do_nothing(index_elements=["id"]))
                stored = connection.execute(select(table).where(table.c.id == key)).mappings().one()
                if any(stored[column] != value for column, value in record.items()):
                    raise ValueError("기존 출처 또는 문단의 내용을 바꾸려면 새 ID가 필요합니다.")
        for record in sorted(entity_records.values(), key=lambda item: item["id"]):
            stmt = insert(entities).values(**record, description="", version=1)
            result = connection.execute(
                stmt.on_conflict_do_update(
                    index_elements=["id"],
                    set_={"label": stmt.excluded.label, "version": entities.c.version + 1},
                    where=entities.c.kind == stmt.excluded.kind,
                )
            )
            if result.rowcount != 1:
                raise ValueError("기존 엔터티 ID의 종류는 바꿀 수 없습니다.")
        for row in sorted(rows, key=lambda item: item.relation_id):
            values = {
                "subject_id": row.candidate_id,
                "relation": row.relation,
                "object_id": row.object_id,
                "polarity": row.polarity,
                "strength": row.strength,
                "scope_crop_id": row.crop_id,
                "passage_id": row.passage_id,
                "review_status": "draft",
                "reviewed_by": None,
                "reviewed_at": None,
            }
            stmt = insert(relations).values(id=row.relation_id, version=1, **values)
            connection.execute(
                stmt.on_conflict_do_update(
                    index_elements=["id"],
                    set_={**values, "version": relations.c.version + 1},
                )
            )
    return len(rows)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv_path", type=Path)
    args = parser.parse_args()
    engine = database_engine(Settings().database_url)
    try:
        count = import_csv(engine, args.csv_path)
    except ValueError as error:
        print(str(error), file=sys.stderr)
        return 1
    except (OSError, csv.Error, SQLAlchemyError):
        print("가져오기 실패. CSV 형식, 마이그레이션, DB 제약을 확인하세요.", file=sys.stderr)
        return 1
    finally:
        engine.dispose()
    print(f"검토 대기 관계 {count}개를 가져왔습니다.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
