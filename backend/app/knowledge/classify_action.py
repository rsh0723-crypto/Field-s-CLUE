"""Record the display classification of a reviewed action version."""

import argparse
import csv
import sys
from pathlib import Path
from typing import Literal

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.engine import Connection
from sqlalchemy.exc import SQLAlchemyError

from app.config import Settings
from app.database import database_engine
from app.knowledge.models import action_display_policies, entities, relations

DisplayKind = Literal["general", "pesticide"]


def classify_action(
    connection: Connection, action_id: str, entity_version: int, kind: DisplayKind
) -> None:
    reviewed = (
        select(relations.c.id)
        .where(
            relations.c.object_id == entities.c.id,
            relations.c.relation == "treated_by",
            relations.c.review_status == "reviewed",
        )
        .exists()
    )
    current = connection.scalar(
        select(entities.c.version).where(
            entities.c.id == action_id, entities.c.kind == "action", reviewed
        )
    )
    if current is None:
        raise ValueError("검토 완료된 조치 관계가 있는 조치 ID를 확인하세요.")
    if current != entity_version:
        raise ValueError("조치의 현재 버전을 확인한 뒤 다시 실행하세요.")
    insert = {"postgresql": postgres_insert, "sqlite": sqlite_insert}[connection.dialect.name]
    statement = insert(action_display_policies).values(
        action_id=action_id, entity_version=entity_version, kind=kind
    )
    connection.execute(
        statement.on_conflict_do_update(
            index_elements=["action_id", "entity_version"], set_={"kind": kind}
        )
    )


def classify_reviewed(connection: Connection, csv_path: Path,
                      pesticide: set[str]) -> dict[str, list[str]]:
    """Every action of a relation CSV whose treated_by is reviewed: general, or pesticide if listed.

    Actions not reviewed yet are left alone and reported, so this can run after each review.
    """
    with csv_path.open(encoding="utf-8-sig", newline="") as stream:
        action_ids = sorted({row["object_id"] for row in csv.DictReader(stream)
                             if row["relation"] == "treated_by"})
    done: dict[str, list[str]] = {"general": [], "pesticide": [], "not_reviewed": []}
    for action_id in action_ids:
        version = connection.scalar(select(entities.c.version).where(entities.c.id == action_id))
        kind: DisplayKind = "pesticide" if action_id in pesticide else "general"
        try:
            classify_action(connection, action_id, version or 0, kind)
            done[kind].append(action_id)
        except ValueError:
            done["not_reviewed"].append(action_id)
    return done


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action_id", nargs="?")
    parser.add_argument("entity_version", type=int, nargs="?")
    parser.add_argument("kind", choices=("general", "pesticide"), nargs="?")
    parser.add_argument("--reviewed-in", type=Path,
                        help="관계 CSV의 조치 중 검토된 것을 한 번에 분류(나머지는 general)")
    parser.add_argument("--pesticide", default="",
                        help="--reviewed-in과 함께: pesticide로 둘 조치 ID(쉼표로 구분)")
    args = parser.parse_args(argv)
    if not args.reviewed_in and None in (args.action_id, args.entity_version, args.kind):
        parser.error("조치 ID·버전·분류, 또는 --reviewed-in 관계 CSV를 적어 주세요.")
    engine = database_engine(Settings().database_url)
    try:
        with engine.begin() as connection:
            if args.reviewed_in:
                pesticide = {item.strip() for item in args.pesticide.split(",") if item.strip()}
                done = classify_reviewed(connection, args.reviewed_in, pesticide)
                for kind, ids in done.items():
                    print(f"{kind}: {len(ids)}개 {', '.join(ids)}")
                return 0
            classify_action(connection, args.action_id, args.entity_version, args.kind)
    except ValueError as error:
        print(str(error), file=sys.stderr)
        return 1
    except SQLAlchemyError:
        print(
            "조치 분류 저장에 실패했습니다. DB 연결과 마이그레이션을 확인하세요.", file=sys.stderr
        )
        return 1
    finally:
        engine.dispose()
    print("조치 버전의 표시 분류를 저장했습니다.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
