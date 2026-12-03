"""Look-alike ordering (2026-12-03): official 'alike' pairs, shared signs, same-part looks."""

from app.rules.candidates import Relation, lookalikes, part_of

CROP = "CROP_X"
LABELS = {
    "S_LEAF_WHITE": "잎에 흰 가루", "S_LEAF_WHITE_SPOT": "잎에 작은 흰 반점",
    "S_FRUIT_WHITE": "과실에 흰 곰팡이", "S_ROT_WHITE": "썩은 부위에 하얀 가루",
    "S_ROT_WHITE_SPORE": "썩은 부위에 하얀 포자",
    "S_WILT": "아랫잎부터 시들어 처짐", "S_STEM": "땅가 줄기가 썩음",
}


def clue(candidate, sign):
    return Relation(candidate, "has_clue", sign, CROP, "reviewed", "support")


def part(candidate, name):
    return Relation(candidate, "applies_to", name, CROP, "reviewed", None)


def test_part_of_takes_the_first_part_named():
    assert part_of("뿌리·땅가 줄기가 검게") == "뿌리"
    assert part_of("과실 병반 안에 검은 곰팡이") == "열매"
    assert part_of("썩은 부위에 하얀 포자") is None


def test_white_on_another_part_does_not_count_as_looking_alike():
    graph = [clue("FOCUS", "S_LEAF_WHITE"), part("FOCUS", "LEAF"),
             clue("FRUIT_MOULD", "S_FRUIT_WHITE"), part("FRUIT_MOULD", "LEAF"),
             clue("LEAF_SPOT", "S_LEAF_WHITE_SPOT"), part("LEAF_SPOT", "LEAF"),
             clue("ANY_ROT", "S_ROT_WHITE"), part("ANY_ROT", "LEAF"),
             clue("ANY_SPORE", "S_ROT_WHITE_SPORE"), part("ANY_SPORE", "LEAF")]
    found = lookalikes(CROP, graph, ["FOCUS"], sign_labels=LABELS, limit=5)
    looks = {item.candidate_id: item.similar_looks for item in found}
    # One shared colour counts on the same named part; a sign naming no part needs a shape too.
    assert looks["LEAF_SPOT"] == ("흰",) and looks["ANY_ROT"] == ("가루", "흰")
    assert looks["FRUIT_MOULD"] == () and looks["ANY_SPORE"] == ()
    assert found[-1].candidate_id == "FRUIT_MOULD"


def test_a_pair_the_official_text_calls_alike_comes_first_even_without_shared_signs():
    graph = [clue("BLIGHT", "S_STEM"), part("BLIGHT", "STEM"),
             clue("OTHER", "S_STEM"), part("OTHER", "STEM"),
             clue("WILT", "S_WILT"), part("WILT", "ROOT")]
    noted = {frozenset(("BLIGHT", "WILT")): "역병의 초기 증상과 비슷하지만"}
    found = lookalikes(CROP, graph, ["BLIGHT"], sign_labels=LABELS, noted=noted)
    assert [item.candidate_id for item in found] == ["WILT", "OTHER"]
    assert found[0].noted == "역병의 초기 증상과 비슷하지만" and found[1].noted is None
    assert [i.candidate_id for i in lookalikes(CROP, graph, ["BLIGHT"])] == ["OTHER"]
