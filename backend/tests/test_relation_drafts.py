"""Draft relations that cite loaded official passages, reviewed by a person before use."""

import csv
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy import select
from test_checklists import farm
from test_records import connect

from app.database import database_engine
from app.knowledge.models import relations
from app.knowledge.official_passages import load as load_passages
from app.knowledge.official_passages import read_manifest, retire
from app.knowledge.relation_drafts import COLUMNS, DraftError, load, main, review, show, withdraw
from app.rules.candidates import Observation, Relation, rank_candidates

NOW = datetime(2026, 11, 23, 3, tzinfo=UTC)
OFFICIAL = Path(__file__).resolve().parents[1] / "data" / "official"
CSV = OFFICIAL / "relations-pepper-anthracnose.csv"


@pytest.fixture
def engine(app_url):
    engine = database_engine(app_url)
    for path in sorted(OFFICIAL.glob("*.json")):
        load_passages(engine, read_manifest(path), now=NOW)
    yield engine
    engine.dispose()


def rows():
    with CSV.open(encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def write(tmp_path, data, name="r.csv"):
    path = tmp_path / name
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(data)
    return path


def test_committed_draft_loads_as_draft_and_reloads_unchanged(engine):
    assert load(engine, CSV) == {"new": 30, "unchanged": 0, "back_to_draft": 0}
    assert load(engine, CSV) == {"new": 0, "unchanged": 30, "back_to_draft": 0}
    with engine.connect() as connection:
        statuses = set(connection.scalars(select(relations.c.review_status)))
        listed = show(connection)
    assert statuses == {"draft"}
    first = next(item for item in listed if item["id"] == "R_ANT_CLUE_SUNKEN_SPOT")
    assert first["subject"] == "탄저병" and "움푹 들어간 원형반점" in first["text"]


def test_every_relation_quotes_its_own_disease(engine):
    load(engine, CSV)
    with engine.connect() as connection:
        listed = show(connection)
    for item in listed:
        topic = "탄저병" if item["id"].startswith("R_ANT_") else "역병"
        assert item["subject"] == topic
        blight_passage = "phytophthora" in item["passage_id"] or "D00000198" in item["passage_id"]
        assert blight_passage == (topic == "역병")


def test_review_makes_a_relation_usable_and_changes_send_it_back(engine, app_url, tmp_path):
    load(engine, CSV)
    with connect(app_url) as client:
        fid = farm(client)
        before = client.get(f"/farms/{fid}/ask", params={"q": "과실 원형 반점"}).json()
        assert all(item["kind"] != "knowledge" for item in before["evidence"])
        result = review(engine, ["R_ANT_CLUE_SUNKEN_SPOT"], "운영자(원문 대조)", now=NOW)
        assert result == {"reviewed": ["R_ANT_CLUE_SUNKEN_SPOT"], "skipped": []}
        after = client.get(f"/farms/{fid}/ask", params={"q": "과실 원형 반점"}).json()
    knowledge = [item for item in after["evidence"] if item["kind"] == "knowledge"]
    assert len(knowledge) == 1 and knowledge[0]["reviewed"] is True
    assert knowledge[0]["text"].startswith("탄저병 → 과실에 약간 움푹 들어간 원형 반점")

    again = review(engine, ["R_ANT_CLUE_SUNKEN_SPOT"], "운영자")
    assert again["skipped"] == ["R_ANT_CLUE_SUNKEN_SPOT"]
    changed = rows()
    changed[2]["passage_id"] = "NCPMS-D00000195-030f31d408d2-P003"
    assert load(engine, write(tmp_path, changed))["back_to_draft"] == 1
    with engine.connect() as connection:
        row = connection.execute(
            select(relations).where(relations.c.id == "R_ANT_CLUE_SUNKEN_SPOT")
        ).mappings().one()
    assert row["review_status"] == "draft" and row["reviewed_by"] is None and row["version"] == 2
    assert withdraw(engine, ["R_ANT_CLUE_RINGS"]) == {"retired": 1}


@pytest.mark.parametrize("change, message", [
    ({"passage_id": "NO-SUCH-P001"}, "공식 원문 문단이 아닙니다"),
    ({"passage_id": "D4-15122567-phytophthora-blight-d7cbfa2d69-P001"}, "범위"),
    ({"polarity": ""}, "polarity"),
    ({"object_kind": "action"}, "목적어 종류"),
    ({"object_id": "PART_FRUIT"}, "다른 종류·이름"),  # an existing part used as a clue
])
def test_rows_that_do_not_match_their_passage_are_refused(engine, tmp_path, change, message):
    data = rows()
    data[2] |= change  # R_ANT_CLUE_SUNKEN_SPOT (has_clue)
    with pytest.raises(DraftError, match=message):
        load(engine, write(tmp_path, data))
    with engine.connect() as connection:
        assert connection.scalar(select(relations.c.id).limit(1)) is None  # all or nothing


def test_retired_sources_cannot_back_new_relations(engine, tmp_path):
    retire(engine, "NCPMS-D00000195-030f31d408d2", "시험", now=NOW)
    with pytest.raises(DraftError, match="대체된 출처"):
        load(engine, CSV)


def test_bad_header_and_reviewer_label(engine, tmp_path):
    bad = tmp_path / "bad.csv"
    bad.write_text("a,b\n1,2\n", encoding="utf-8")
    with pytest.raises(DraftError, match="열이 계약"):
        load(engine, bad)
    load(engine, CSV)
    with pytest.raises(DraftError, match="검토자"):
        review(engine, ["R_ANT_CLUE_RINGS"], " ")
    with pytest.raises(DraftError, match="찾지 못했습니다"):
        review(engine, ["R_NONE"], "운영자")


def test_reviewed_graph_drives_candidates_and_the_distinguishing_question(engine):
    load(engine, CSV)
    review(engine, [r["relation_id"] for r in rows()], "운영자(원문 대조)", now=NOW)
    with engine.connect() as connection:
        knowledge = [
            Relation(r.subject_id, r.relation, r.object_id, r.scope_crop_id, r.review_status,
                     r.polarity, r.strength)
            for r in connection.execute(select(relations))
        ]
    ranking = rank_candidates(
        "CROP_PEPPER", knowledge, [Observation("CLUE_FRUIT_SUNKEN_ROUND_SPOT", "support")]
    )
    ids = [candidate.id for candidate in ranking.candidates]
    assert ids[0] == "CAND_PEPPER_ANTHRACNOSE" and "CAND_PEPPER_PHYTOPHTHORA" in ids
    unseen = rank_candidates("CROP_PEPPER", knowledge, [])
    assert unseen.question is not None
    assert unseen.question.id in {"Q_FRUIT_SUNKEN_SPOT", "Q_STEM_BASE_ROT"}


def test_cli(engine, capsys, monkeypatch):
    assert main(["load", str(CSV)]) == 0
    assert "'new': 30" in capsys.readouterr().out
    assert main(["show", "--status", "draft"]) == 0
    out = capsys.readouterr().out
    assert "[draft] R_ANT_ACT_HEALTHY_SEED" in out and "classify_action" in out
    assert main(["review", "R_ANT_RISK_MONSOON", "--reviewer", "운영자(원문 대조)"]) == 0
    assert "R_ANT_RISK_MONSOON" in capsys.readouterr().out
    assert main(["review", "R_NONE", "--reviewer", "운영자"]) == 1


def test_topic_review_covers_only_that_disease_drafts(engine):
    from app.knowledge.relation_drafts import drafts_of

    load(engine, CSV)
    blight = drafts_of(engine, "역병")
    assert blight and all(item.startswith("R_PHY_") for item in blight)
    review(engine, blight, "운영자(원문 대조)", now=NOW)
    with engine.connect() as connection:
        reviewed = {item["id"] for item in show(connection, "reviewed")}
        assert reviewed == set(blight)
        assert all(item["subject"] == "탄저병" for item in show(connection, "draft"))
    assert drafts_of(engine, "역병") == []
