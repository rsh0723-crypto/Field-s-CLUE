"""0006: signs that fit only one group of look-alike diseases (e.g. viruses) name the group."""

import pytest

from app.agent import symptoms
from app.rules.candidates import Candidate, Ranking, Relation

LABELS = {"V1": "합성바이러스가", "V2": "합성바이러스나", "F1": "합성흰가루병"}
GROUPS = {"합성바이러스가": "바이러스병", "합성바이러스나": "바이러스병"}
SIGNS = {"C_MOSAIC": {"label": "잎에 얼룩덜룩한 무늬"}, "C_WHITE": {"label": "잎에 흰 가루"},
         "C_SHOOT": {"label": "새순 괴사"}}


def clue(candidate, sign):
    return Relation(candidate, "has_clue", sign, "CROP", "reviewed", "support")


KNOWLEDGE = [clue("V1", "C_MOSAIC"), clue("V2", "C_MOSAIC"), clue("F1", "C_WHITE"),
             clue("F1", "C_MOSAIC"), clue("V2", "C_SHOOT")]
ONLY_VIRUS = [clue("V1", "C_MOSAIC"), clue("V2", "C_SHOOT"), clue("F1", "C_WHITE")]


def ranking(ids, gate=None):
    return Ranking(tuple(Candidate(i, 1, True) for i in ids), (), (), 1.0,
                   "held" if gate else "shown", gate, None)


@pytest.fixture(autouse=True)
def groups(monkeypatch):
    monkeypatch.setattr(symptoms, "group_of", lambda crop, label: GROUPS.get(label))


def judge(ids, present, gate=None):
    usable = [{"clue_id": c, "state": "support"} for c in present]
    return symptoms.judge(ranking(ids, gate), KNOWLEDGE, usable, LABELS, SIGNS, "고추")


def test_signs_fitting_only_one_group_name_the_group_instead_of_holding():
    result = judge(["V1", "V2"], ["C_MOSAIC"])
    assert result["status"] == "suspected" and result["kind"] == "group"
    assert result["title"] == "바이러스병 의심"
    assert result["members"] == ["합성바이러스가", "합성바이러스나"]
    assert result["basis"] == ["잎에 얼룩덜룩한 무늬"]
    assert "확진이 아니에요" in result["note"]


def test_signs_fitting_different_diseases_still_hold():
    result = judge(["V1", "V2", "F1"], ["C_MOSAIC"])
    assert result["status"] == "held" and "합성흰가루병" in result["reason"]


def test_blocking_gates_hold_a_group_too():
    assert judge(["V1", "V2"], ["C_MOSAIC"], "conflicting_evidence")["status"] == "held"


def test_one_disease_keeps_its_own_name():
    result = judge(["F1"], ["C_WHITE"])
    assert result["title"] == "합성흰가루병 의심" and result["kind"] == "disease"
    assert result["members"] == []


def test_signs_of_different_diseases_in_one_group_name_the_group():
    # User decision 2026-12-04: 잎 쪼그라듦(several viruses) + 새순 괴사(another virus)
    # → 바이러스병 의심.
    usable = [{"clue_id": c, "state": "support"} for c in ("C_MOSAIC", "C_SHOOT")]
    result = symptoms.judge(ranking(["V1", "V2"]), ONLY_VIRUS, usable, LABELS, SIGNS, "고추")
    assert result["status"] == "suspected" and result["title"] == "바이러스병 의심"
    assert result["members"] == ["합성바이러스가", "합성바이러스나"]


def test_signs_reaching_outside_the_group_still_hold():
    usable = [{"clue_id": c, "state": "support"} for c in ("C_MOSAIC", "C_WHITE")]
    result = symptoms.judge(ranking(["V1", "F1"]), ONLY_VIRUS, usable, LABELS, SIGNS, "고추")
    assert result["status"] == "held"
