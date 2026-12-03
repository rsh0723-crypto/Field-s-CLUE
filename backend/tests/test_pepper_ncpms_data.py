"""0006 PR C: the committed NCPMS pepper files and draft relations load, and the rules use them.

Real committed data (official text, Claude drafts), reviewed here only inside the test DB.
"""

import csv
import json
from pathlib import Path

import pytest
from test_checklists import farm
from test_records import connect

from app.database import database_engine
from app.knowledge.official_passages import load, load_dir, passage_id, read_manifest
from app.knowledge.relation_drafts import load as load_relations
from app.knowledge.relation_drafts import review
from app.knowledge.scopes import (
    GROUPS_PATH,
    NOTED_LOOKALIKES_PATH,
    VECTORS_PATH,
    all_scopes,
    read_groups,
    scopes_for_crop,
)

OFFICIAL = Path(__file__).resolve().parents[1] / "data" / "official"
CSVS = ("relations-pepper-anthracnose.csv", "relations-pepper-ncpms.csv")


def ids(name):
    with (OFFICIAL / name).open(encoding="utf-8") as stream:
        return [row["relation_id"] for row in csv.DictReader(stream)]


@pytest.fixture
def engine(app_url):
    engine = database_engine(app_url)
    for path in sorted(OFFICIAL.glob("*.json")):
        load(engine, read_manifest(path))
    results = load_dir(engine, OFFICIAL / "ncpms-pepper")
    assert all("error" not in result for _, result in results), results
    yield engine
    engine.dispose()


def test_catalog_registers_every_pepper_disease_and_the_virus_group():
    scopes = scopes_for_crop("고추")
    assert len(scopes) == 25
    viruses = {s.topic for s in all_scopes() if s.group == "바이러스병"}
    assert viruses == {"누른모자이크병", "모자이크병", "옆맥투명병", "위조병", "원형반점병"}
    # 2026-12-03: TSWV has no NCPMS text saying it is a virus disease, so it is judged alone.
    assert "토마토반점위조바이러스(TSWV)" not in viruses


def test_every_group_member_cites_a_passage_that_says_virus():
    """Each member of disease-groups.json names an NCPMS passage committed here whose text
    says 바이러스, and the quote matches that passage word for word."""
    data = json.loads(GROUPS_PATH.read_text(encoding="utf-8"))
    passages = {}
    for path in (OFFICIAL / "ncpms-pepper").glob("ncpms-pepper-*.json"):
        manifest = json.loads(path.read_text(encoding="utf-8"))
        source = manifest["source"]
        for ordinal, item in enumerate(manifest["passages"], start=1):
            passages[passage_id(source["id"], ordinal)] = (source["topic"], item["text"])
    members = data["groups"]["고추"]["바이러스병"]
    assert "D00004471" not in members
    for key, evidence in members.items():
        topic, text = passages[evidence["passage_id"]]
        assert key in evidence["passage_id"] and topic == evidence["topic"]
        assert evidence["quote"] == text and "바이러스" in text


def test_a_member_without_a_cited_passage_is_not_grouped(tmp_path):
    path = tmp_path / "groups.json"
    path.write_text(json.dumps({"groups": {"고추": {"바이러스병": {
        "D1": {"topic": "합성병가", "passage_id": "NCPMS-D1-x-P001", "quote": "바이러스"},
        "D2": {"topic": "합성병나"}}}}}, ensure_ascii=False), encoding="utf-8")
    assert read_groups(path) == {("고추", "D1"): "바이러스병"}


def test_drafts_cite_loaded_passages_of_their_own_disease(engine):
    counts = [load_relations(engine, OFFICIAL / name) for name in CSVS]
    assert counts[1]["new"] == len(ids(CSVS[1])) and counts[1]["back_to_draft"] == 0
    assert counts[0]["back_to_draft"] == 0  # shared ids keep the reviewed labels


@pytest.fixture
def reviewed(engine):
    for name in CSVS:
        load_relations(engine, OFFICIAL / name)
        review(engine, ids(name), "운영자(원문 대조)")
    return engine


def assess(client, fid, *signs):
    obs = ",".join(f"{sign}:support" for sign in signs)
    return client.get(f"/farms/{fid}/symptoms/assess", params={"obs": obs}).json()


def test_reviewed_relations_judge_diseases_groups_and_narrow(reviewed):
    with connect(reviewed.url.render_as_string(hide_password=False)) as client:
        fid = farm(client)
        powdery = assess(client, fid, "CLUE_LEAF_WHITE_POWDER")
        virus = assess(client, fid, "CLUE_LEAF_MOSAIC")
        sunken = assess(client, fid, "CLUE_FRUIT_SUNKEN_ROUND_SPOT")
        both = assess(client, fid, "CLUE_FRUIT_SUNKEN_ROUND_SPOT", "CLUE_FRUIT_CONCENTRIC_RINGS")
    assert powdery["judgment"]["title"] == "흰가루병 의심"
    assert virus["judgment"]["title"] == "바이러스병 의심"
    assert len(virus["judgment"]["members"]) == 4
    assert sunken["judgment"]["status"] == "held" and sunken["next_sign"]  # 탄저병 or 검은곰팡이병
    assert both["judgment"]["title"] == "탄저병 의심"


def test_lookalikes_follow_shared_signs_and_parts(reviewed):
    with connect(reviewed.url.render_as_string(hide_password=False)) as client:
        fid = farm(client)
        anthracnose = assess(client, fid, "CLUE_FRUIT_SUNKEN_ROUND_SPOT",
                             "CLUE_FRUIT_CONCENTRIC_RINGS")
        virus = assess(client, fid, "CLUE_LEAF_MOSAIC")
        brown = assess(client, fid, "CLUE_LEAF_SMALL_BROWN_SPOTS")
    first = anthracnose["lookalikes"][0]
    assert first["label"] == "검은곰팡이병"
    assert first["shared_signs"] == ["과실에 약간 움푹 들어간 원형 반점"]
    assert all(item["label"] != "역병" for item in anthracnose["lookalikes"])
    assert {c["label"] for c in anthracnose["compare"]["candidates"]} >= {"탄저병", "검은곰팡이병"}
    # Inside the virus group a sign that only 모자이크병 has is still asked.
    assert virus["next_sign"]["id"] == "CLUE_NEW_LEAF_NARROW_FERN"
    possible = {c["label"] for c in brown["possible"]}
    assert possible == {"점무늬병", "점무늬병, 흰별무늬병", "겹무늬병"}


def test_same_part_lookalikes_prefer_close_wording_and_count_a_group_once(reviewed):
    with connect(reviewed.url.render_as_string(hide_password=False)) as client:
        fid = farm(client)
        powdery = assess(client, fid, "CLUE_LEAF_WHITE_POWDER")
    names = [item["label"] for item in powdery["lookalikes"]]
    groups = [item["group"] for item in powdery["lookalikes"]]
    # Leaf diseases with white marks on the leaf first (2026-12-03: one sign pair on the same
    # part); not the viruses by id.
    assert names[0] == "흰무늬병" and powdery["lookalikes"][0]["similar_looks"] == ["흰"]
    assert not {"누른모자이크병", "모자이크병", "옆맥투명병", "위조병"} & set(names)
    assert groups.count("바이러스병") <= 1


def committed_passages():
    passages = {}
    for path in (OFFICIAL / "ncpms-pepper").glob("ncpms-pepper-*.json"):
        manifest = json.loads(path.read_text(encoding="utf-8"))
        source = manifest["source"]
        for ordinal, item in enumerate(manifest["passages"], start=1):
            passages[passage_id(source["id"], ordinal)] = (source["topic"], item["text"])
    return passages


def test_vectors_and_noted_lookalikes_quote_committed_passages():
    passages = committed_passages()
    vectors = json.loads(VECTORS_PATH.read_text(encoding="utf-8"))["vectors"]["고추"]
    assert set(vectors) == {"진딧물", "총채벌레"}
    for vector, entry in vectors.items():
        assert all(vector in name for name in entry["search_names"])
        for key, evidence in entry["diseases"].items():
            topic, text = passages[evidence["passage_id"]]
            assert key in evidence["passage_id"] and topic == evidence["topic"]
            assert evidence["quote"] == text and vector in text and "방제" in text
    noted = json.loads(NOTED_LOOKALIKES_PATH.read_text(encoding="utf-8"))["lookalikes"]["고추"]
    for entry in noted:
        for side in ("similar", "difference"):
            topic, text = passages[entry[side]["passage_id"]]
            assert entry[side]["quote"] == text and topic == entry[side]["topic"]
        assert "비슷" in entry["similar"]["quote"]


def test_virus_judgment_shows_vector_registries_and_blight_names_the_noted_lookalike(reviewed):
    with connect(reviewed.url.render_as_string(hide_password=False)) as client:
        fid = farm(client)
        virus = assess(client, fid, "CLUE_LEAF_MOSAIC")
        blight = assess(client, fid, "CLUE_STEM_BASE_DARK_ROT", "CLUE_STEM_INNER_BROWN_ROT")
        powdery = assess(client, fid, "CLUE_LEAF_WHITE_POWDER")
        path = f"/farms/{fid}/pesticide-registrations"
        aphids = client.get(path, params={"disease": "진딧물"}).json()
        unknown = client.get(path, params={"disease": "합성나방"})
    vectors = {item["vector"]: item for item in virus["vectors"]}
    assert set(vectors) == {"진딧물"}  # leaf mosaic fits the aphid-borne members only
    assert "모자이크병" in vectors["진딧물"]["diseases"]
    assert "진딧물" in vectors["진딧물"]["sources"][0]["quote"]
    assert powdery["vectors"] == []
    assert aphids["vector"] is True and aphids["available"] is False
    assert unknown.status_code == 404
    assert blight["judgment"]["title"] == "역병 의심"
    first = blight["lookalikes"][0]
    assert first["label"] == "시들음병" and "비슷" in first["noted"]["similar"]["quote"]
    assert "역병과는 달리" in first["noted"]["difference"]["quote"]
