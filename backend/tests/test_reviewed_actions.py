from datetime import UTC, datetime

import pytest
from sqlalchemy import insert, update

from app.database import database_engine
from app.knowledge import classify_action as classifier
from app.knowledge.actions import PESTICIDE_LOOKUP_URL, ReviewedAction, get_reviewed_actions
from app.knowledge.models import action_display_policies, entities, passages, relations, sources

CANDIDATE = "CAND_SYN_1"
CROP = "CROP_SYN_1"
GENERAL = "ACTION_SYN_GENERAL"
DRAFT = "ACTION_SYN_DRAFT"
RETIRED = "ACTION_SYN_RETIRED"
PESTICIDE = "ACTION_SYN_PESTICIDE"
UNCLASSIFIED = "ACTION_SYN_UNCLASSIFIED"
INVALID_URL = "ACTION_SYN_INVALID_URL"
NOW = datetime(2026, 1, 1, tzinfo=UTC)
SOURCE_URL = "https://example.invalid/source"


@pytest.fixture
def engine(app_url):
    db = database_engine(app_url)
    action_ids = (GENERAL, DRAFT, RETIRED, PESTICIDE, UNCLASSIFIED, INVALID_URL)
    with db.begin() as connection:
        connection.execute(
            insert(entities),
            [
                {
                    "id": key,
                    "kind": kind,
                    "label": key,
                    "description": "Synthetic text",
                    "version": 1,
                }
                for key, kind in (
                    (CANDIDATE, "candidate"),
                    (CROP, "crop"),
                    *((key, "action") for key in action_ids),
                )
            ],
        )
        connection.execute(
            insert(sources),
            [
                {
                    "id": key,
                    "title": "Synthetic source",
                    "url": url,
                    "publisher": "Synthetic publisher",
                    "collected_at": NOW,
                    "license": "Fixture",
                }
                for key, url in (("SOURCE_SYN_OK", SOURCE_URL), ("SOURCE_SYN_BAD", "/relative"))
            ],
        )
        connection.execute(
            insert(passages),
            [
                {
                    "id": key,
                    "source_id": source,
                    "ordinal": 1,
                    "text": "Synthetic passage",
                    "locator": "1",
                }
                for key, source in (
                    ("PASSAGE_SYN_OK", "SOURCE_SYN_OK"),
                    ("PASSAGE_SYN_BAD", "SOURCE_SYN_BAD"),
                )
            ],
        )
        connection.execute(
            insert(relations),
            [
                {
                    "id": "REL_" + action,
                    "subject_id": CANDIDATE,
                    "relation": "treated_by",
                    "object_id": action,
                    "scope_crop_id": CROP,
                    "passage_id": "PASSAGE_SYN_BAD" if action == INVALID_URL else "PASSAGE_SYN_OK",
                    "review_status": "draft"
                    if action == DRAFT
                    else ("retired" if action == RETIRED else "reviewed"),
                    "reviewed_by": "Synthetic reviewer",
                    "reviewed_at": NOW,
                    "version": 1,
                }
                for action in action_ids
            ],
        )
        # A previous classification must still obey the relationship's current visibility.
        connection.execute(
            insert(action_display_policies),
            [
                {"action_id": action, "entity_version": 1, "kind": "general"}
                for action in (DRAFT, RETIRED)
            ],
        )
    yield db
    db.dispose()


def test_only_reviewed_current_general_actions_with_public_source_are_exposed(engine):
    with engine.begin() as connection:
        classifier.classify_action(connection, GENERAL, 1, "general")
        classifier.classify_action(connection, INVALID_URL, 1, "general")
        classifier.classify_action(connection, PESTICIDE, 1, "pesticide")
        result = get_reviewed_actions(connection, CANDIDATE)
        assert result.actions == (
            ReviewedAction(GENERAL, CROP, GENERAL, "Synthetic text", SOURCE_URL),
        )
        assert result.pesticide_lookup_url == PESTICIDE_LOOKUP_URL
        assert get_reviewed_actions(connection, "CAND_SYN_UNKNOWN").actions == ()


def test_classification_tracks_entity_version_and_rejects_unreviewed_actions(engine):
    with engine.begin() as connection:
        with pytest.raises(ValueError, match="검토 완료"):
            classifier.classify_action(connection, DRAFT, 1, "general")
        classifier.classify_action(connection, GENERAL, 1, "general")
        connection.execute(
            update(entities)
            .where(entities.c.id == GENERAL)
            .values(version=2, description="New synthetic text")
        )
        assert get_reviewed_actions(connection, CANDIDATE).actions == ()
        with pytest.raises(ValueError, match="현재 버전"):
            classifier.classify_action(connection, GENERAL, 1, "general")
        classifier.classify_action(connection, GENERAL, 2, "pesticide")
        result = get_reviewed_actions(connection, CANDIDATE)
        assert result.actions == ()
        assert result.pesticide_lookup_url == PESTICIDE_LOOKUP_URL


def test_operator_cli_persists_classification(engine, monkeypatch):
    monkeypatch.setattr("sys.argv", ["classify_action", GENERAL, "1", "general"])
    assert classifier.main() == 0
    with engine.connect() as connection:
        assert get_reviewed_actions(connection, CANDIDATE).actions[0].action_id == GENERAL


def test_bulk_classification_covers_reviewed_actions_only(app_url, tmp_path):
    import csv as csv_module
    from pathlib import Path

    from sqlalchemy import select

    from app.database import database_engine
    from app.knowledge.classify_action import classify_reviewed
    from app.knowledge.models import action_display_policies
    from app.knowledge.official_passages import load as load_passages
    from app.knowledge.official_passages import load_dir, read_manifest
    from app.knowledge.relation_drafts import load as load_relations
    from app.knowledge.relation_drafts import review

    official = Path(__file__).resolve().parents[1] / "data" / "official"
    engine = database_engine(app_url)
    for path in sorted(official.glob("*.json")):
        load_passages(engine, read_manifest(path))
    load_dir(engine, official / "ncpms-pepper")
    relation_csv = official / "relations-pepper-ncpms.csv"
    load_relations(engine, relation_csv)
    with relation_csv.open(encoding="utf-8") as stream:
        powdery = [r["relation_id"] for r in csv_module.DictReader(stream)
                   if r["relation_id"].startswith(("R_PMD_", "R_BBW1_"))]
    review(engine, powdery, "운영자(원문 대조)")
    with engine.begin() as connection:
        done = classify_reviewed(connection, relation_csv, {"ACT_APHID_CONTROL"})
        kinds = dict(connection.execute(select(action_display_policies.c.action_id,
                                               action_display_policies.c.kind)).all())
    assert "ACT_AVOID_EXCESS_NITROGEN" in done["general"]
    assert done["pesticide"] == ["ACT_APHID_CONTROL"] and kinds["ACT_APHID_CONTROL"] == "pesticide"
    assert "ACT_LIME_PH" in done["not_reviewed"] and "ACT_LIME_PH" not in kinds
