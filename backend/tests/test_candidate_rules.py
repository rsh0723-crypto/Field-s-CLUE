from dataclasses import replace
from itertools import product

import pytest

from app.rules.candidates import (
    RULE_VERSION,
    Observation,
    PhotoQuality,
    Relation,
    next_question,
    rank_candidates,
)
from app.rules.config import GateSettings

CROP = "CROP_SYN_1"
OTHER_CROP = "CROP_SYN_2"
A = "CAND_SYN_A"
B = "CAND_SYN_B"
X = "CLUE_SYN_X"
Y = "CLUE_SYN_Y"
Z = "CLUE_SYN_Z"
PART = "PART_SYN_1"
QUESTION = "QUESTION_SYN_1"


def relation(candidate, kind, object_id, **kwargs):
    return Relation(candidate, kind, object_id, CROP, review_status="reviewed", **kwargs)


BASE = (
    relation(A, "applies_to", CROP),
    relation(B, "applies_to", CROP),
    relation(A, "has_clue", X, polarity="support", strength=2),
    relation(B, "has_clue", Y, polarity="support"),
    relation(A, "distinguished_by", QUESTION),
)


def ids(result):
    return {candidate.id for candidate in result.candidates}


def test_when_all_unknown_hold_and_choose_question():
    result = rank_candidates(CROP, BASE, (Observation(X, "unknown"), Observation(Y, "unreadable")))
    assert result.outcome == "held"
    assert result.gate_reason == "ask_distinguishing_question"
    assert result.rule_version == RULE_VERSION
    assert result.missing_clue_ids == (X, Y)
    assert result.question.id == QUESTION
    assert all(candidate.score == 0 for candidate in result.candidates)


def test_absence_does_not_reverse_polarity_or_exclude():
    rules = (
        *BASE,
        relation(A, "has_clue", Z, polarity="counter", strength=5),
        relation(B, "has_clue", Z, polarity="exclude"),
    )
    result = rank_candidates(
        CROP,
        rules,
        (Observation(X, "support"), Observation(Y, "counter"), Observation(Z, "counter")),
    )
    assert ids(result) == {A, B}
    assert not result.excluded_ids
    assert [(candidate.id, candidate.score) for candidate in result.candidates] == [(A, 2), (B, 0)]
    assert result.coverage == 1.0
    assert result.outcome == "shown"


def test_confirmed_exclusion_only_removes_linked_candidate():
    rules = (*BASE, relation(B, "has_clue", Z, polarity="exclude"))
    result = rank_candidates(CROP, rules, (Observation(X, "support"), Observation(Z, "support")))
    assert ids(result) == {A}
    assert result.excluded_ids == (B,)


def test_conflicting_evidence_holds():
    rules = (*BASE, relation(A, "has_clue", Z, polarity="counter"))
    result = rank_candidates(CROP, rules, (Observation(X, "support"), Observation(Z, "support")))
    assert result.gate_reason == "conflicting_evidence"
    assert result.outcome == "held"

    result = rank_candidates(
        CROP,
        BASE,
        (Observation(X, "support"), Observation(X, "counter")),
        asked_question_ids={QUESTION},
    )
    assert result.gate_reason == "conflicting_evidence"
    assert result.outcome == "held"


def test_unreadable_required_photo_and_reviewed_photo_disagreement_hold():
    rules = (*BASE, relation(A, "applies_to", PART))
    observations = (Observation(X, "support"),)
    retake = rank_candidates(
        CROP,
        rules,
        observations,
        photos=iter((PhotoQuality(PART, "unreadable"),)),
    )
    assert retake.gate_reason == "retake_photo"

    mismatch = rank_candidates(
        CROP,
        rules,
        observations,
        photos=(PhotoQuality(PART, "retake"), PhotoQuality(PART, "ok")),
        reviewed_photo_observations=(Observation(X, "counter"),),
    )
    assert mismatch.gate_reason == "confirm_photo_answer"
    assert mismatch.photo_mismatch_clue_ids == (X,)
    assert mismatch.candidates[0].score == 2


def test_out_of_scope_and_exhausted_questions_hold():
    assert rank_candidates(OTHER_CROP, BASE, ()).gate_reason == "expert_confirmation"
    assert (
        rank_candidates(
            CROP,
            BASE,
            (),
            asked_question_ids={QUESTION},
        ).gate_reason
        == "expert_confirmation"
    )


def test_draft_retired_and_other_crop_relations_are_ignored():
    excluded = relation(A, "has_clue", X, polarity="exclude")
    rules = (
        *BASE,
        replace(excluded, review_status="draft"),
        replace(excluded, review_status="retired"),
        replace(excluded, scope_crop_id=OTHER_CROP),
        replace(relation("CAND_SYN_OTHER", "applies_to", CROP), review_status="draft"),
    )
    assert rank_candidates(CROP, rules, (Observation(X, "support"),)) == rank_candidates(
        CROP,
        BASE,
        (Observation(X, "support"),),
    )


def test_question_prefers_balanced_split_and_stable_tie_breaks():
    candidates = {A, B, "CAND_SYN_C", "CAND_SYN_D"}
    rules = (
        *BASE,
        *(relation(candidate, "distinguished_by", "QUESTION_SYN_2") for candidate in (A, B)),
        *(relation(candidate, "distinguished_by", "QUESTION_SYN_3") for candidate in (A, B)),
        *(relation(candidate, "distinguished_by", "QUESTION_SYN_ALL") for candidate in candidates),
    )
    assert next_question(CROP, rules, candidates).id == "QUESTION_SYN_2"
    assert next_question(CROP, rules, candidates, {"QUESTION_SYN_2"}).id == "QUESTION_SYN_3"


def test_replacing_any_observation_with_unknown_never_removes_candidates():
    rules = (*BASE, relation(B, "has_clue", Z, polarity="exclude"))
    for states in product(("support", "counter", "unknown", "unreadable"), repeat=3):
        observations = [
            Observation(clue, state) for clue, state in zip((X, Y, Z), states, strict=True)
        ]
        original = ids(rank_candidates(CROP, rules, observations))
        for index, observation in enumerate(observations):
            changed = observations.copy()
            changed[index] = replace(observation, state="unknown")
            assert original <= ids(rank_candidates(CROP, rules, changed))


def test_provisional_settings_are_configurable():
    rules = (*BASE, relation(A, "has_clue", Z, polarity="support"))
    observations = (Observation(X, "support"),)
    assert rank_candidates(CROP, rules, observations).outcome == "held"
    assert (
        rank_candidates(
            CROP,
            rules,
            observations,
            settings=GateSettings(minimum_coverage=0.5),
        ).outcome
        == "shown"
    )
    with pytest.raises(ValueError, match="minimum_coverage"):
        GateSettings(minimum_coverage=0)
