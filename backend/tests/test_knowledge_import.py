import csv

import pytest
from sqlalchemy import select

from app.database import database_engine
from app.knowledge.import_csv import Row, import_csv
from app.knowledge.models import entities, passages, relations, sources

SYNTHETIC_ROW = {
    "relation_id": "REL_SYN_1",
    "candidate_id": "CAND_SYN_1",
    "candidate_label": "Synthetic candidate",
    "relation": "risk_condition",
    "object_id": "CLUE_SYN_1",
    "object_kind": "clue",
    "object_label": "Synthetic condition",
    "crop_id": "CROP_SYN_1",
    "crop_label": "Synthetic crop",
    "source_id": "SOURCE_SYN_1",
    "source_title": "Synthetic source",
    "source_url": "https://example.invalid/source",
    "publisher": "Synthetic publisher",
    "license": "Synthetic fixture",
    "passage_id": "PASSAGE_SYN_1",
    "ordinal": 1,
    "passage_text": "Synthetic text with no domain criteria.",
    "locator": "Fixture 1",
}


def write_csv(path, *rows):
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(Row.model_fields))
        writer.writeheader()
        writer.writerows(rows)


@pytest.fixture
def engine(app_url):
    db = database_engine(app_url)
    yield db
    db.dispose()


def test_import_and_reimport_revise_same_ids_as_draft(engine, tmp_path):
    path = tmp_path / "synthetic.csv"
    write_csv(path, SYNTHETIC_ROW)
    assert import_csv(engine, path) == 1
    with engine.connect() as connection:
        relation = connection.execute(select(relations)).mappings().one()
        assert relation.version == 1
        assert relation.review_status == "draft"
        assert relation.passage_id == "PASSAGE_SYN_1"
        assert connection.execute(select(sources.c.id)).scalar_one() == "SOURCE_SYN_1"
        assert connection.execute(select(passages.c.source_id)).scalar_one() == "SOURCE_SYN_1"

    write_csv(path, {**SYNTHETIC_ROW, "candidate_label": "Updated synthetic candidate"})
    assert import_csv(engine, path) == 1
    with engine.connect() as connection:
        relation = connection.execute(select(relations)).mappings().one()
        candidate = (
            connection.execute(select(entities).where(entities.c.id == "CAND_SYN_1"))
            .mappings()
            .one()
        )
        assert (relation.id, relation.version, relation.review_status) == ("REL_SYN_1", 2, "draft")
        assert (candidate.version, candidate.label) == (2, "Updated synthetic candidate")


@pytest.mark.parametrize(
    "changes",
    [
        {"relation": "unknown"},
        {"object_kind": "action"},
        {"passage_id": ""},
        {"source_url": "file:///synthetic.csv"},
        {"strength": 0},
        {"relation": "has_clue"},
    ],
)
def test_bad_row_rejects_entire_batch(engine, tmp_path, changes):
    path = tmp_path / "invalid.csv"
    write_csv(path, SYNTHETIC_ROW, {**SYNTHETIC_ROW, "relation_id": "REL_SYN_2", **changes})
    with pytest.raises(ValueError, match="CSV"):
        import_csv(engine, path)
    with engine.connect() as connection:
        assert not connection.execute(select(relations)).all()


def test_bad_header_and_conflicting_persisted_source(engine, tmp_path):
    path = tmp_path / "invalid.csv"
    path.write_text("relation_id,candidate_id\nREL_SYN_1,CAND_SYN_1\n", encoding="utf-8")
    with pytest.raises(ValueError, match="CSV 열"):
        import_csv(engine, path)
    write_csv(path, SYNTHETIC_ROW)
    import_csv(engine, path)
    write_csv(path, {**SYNTHETIC_ROW, "passage_text": "Changed content with a reused ID"})
    with pytest.raises(ValueError, match="새 ID"):
        import_csv(engine, path)
    with engine.connect() as connection:
        assert connection.execute(select(relations.c.version)).scalar_one() == 1
