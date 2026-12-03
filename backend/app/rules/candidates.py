from collections import defaultdict
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from typing import Literal

from app.rules.config import DEFAULT_GATE_SETTINGS, GateSettings

RULE_VERSION = "1"
RelationKind = Literal["applies_to", "has_clue", "distinguished_by", "treated_by", "risk_condition"]
ClueState = Literal["support", "counter", "unknown", "unreadable"]
GateReason = Literal[
    "retake_photo",
    "ask_distinguishing_question",
    "conflicting_evidence",
    "confirm_photo_answer",
    "expert_confirmation",
]


@dataclass(frozen=True)
class Relation:
    candidate_id: str
    relation: RelationKind
    object_id: str
    scope_crop_id: str
    review_status: Literal["draft", "reviewed", "retired"] = "draft"
    polarity: Literal["support", "counter", "exclude"] | None = None
    strength: int | None = None


@dataclass(frozen=True)
class Observation:
    clue_id: str
    state: ClueState


@dataclass(frozen=True)
class PhotoQuality:
    part_id: str
    quality: Literal["ok", "retake", "unreadable"]


@dataclass(frozen=True)
class Question:
    id: str
    linked_count: int
    other_count: int


@dataclass(frozen=True)
class Candidate:
    id: str
    score: int
    has_support: bool


@dataclass(frozen=True)
class Ranking:
    candidates: tuple[Candidate, ...]
    excluded_ids: tuple[str, ...]
    missing_clue_ids: tuple[str, ...]
    coverage: float
    outcome: Literal["shown", "held"]
    gate_reason: GateReason | None
    question: Question | None
    photo_mismatch_clue_ids: tuple[str, ...] = ()
    rule_version: str = RULE_VERSION


def _reviewed(relations: Iterable[Relation], crop_id: str) -> set[Relation]:
    return {
        item
        for item in relations
        if item.review_status == "reviewed" and item.scope_crop_id == crop_id
    }


def next_question(
    crop_id: str,
    relations: Iterable[Relation],
    candidate_ids: Collection[str],
    asked_question_ids: Collection[str] = (),
) -> Question | None:
    """Choose the reviewed question with the most balanced split of remaining candidates."""
    candidates = set(candidate_ids)
    asked = set(asked_question_ids)
    linked: dict[str, set[str]] = defaultdict(set)
    for item in _reviewed(relations, crop_id):
        if (
            item.relation == "distinguished_by"
            and item.candidate_id in candidates
            and item.object_id not in asked
        ):
            linked[item.object_id].add(item.candidate_id)
    questions = [
        Question(question_id, len(group), len(candidates) - len(group))
        for question_id, group in linked.items()
        if len(group) < len(candidates)
    ]
    return min(
        questions,
        key=lambda question: (-min(question.linked_count, question.other_count), question.id),
        default=None,
    )


@dataclass(frozen=True)
class SignQuestion:
    clue_id: str
    linked_count: int
    other_count: int


def next_sign(
    crop_id: str,
    relations: Iterable[Relation],
    candidate_ids: Collection[str],
    answered_clue_ids: Collection[str] = (),
) -> SignQuestion | None:
    """The unanswered reviewed sign that splits the given candidates most evenly.

    Asked as "이것도 보이나요?" when the confirmed signs fit several diseases. Only supporting
    relations count; a sign every candidate shares cannot split them and is never asked.
    """
    candidates = set(candidate_ids)
    if len(candidates) < 2:
        return None
    answered = set(answered_clue_ids)
    linked: dict[str, set[str]] = defaultdict(set)
    for item in _reviewed(relations, crop_id):
        if (item.relation == "has_clue" and item.polarity == "support"
                and item.candidate_id in candidates and item.object_id not in answered):
            linked[item.object_id].add(item.candidate_id)
    options = [SignQuestion(clue, len(group), len(candidates) - len(group))
               for clue, group in linked.items() if len(group) < len(candidates)]
    return min(options, key=lambda q: (-min(q.linked_count, q.other_count), q.clue_id),
               default=None)


@dataclass(frozen=True)
class LookAlike:
    candidate_id: str
    shared_signs: tuple[str, ...]
    shared_parts: tuple[str, ...]
    group: str | None = None
    similar_looks: tuple[str, ...] = ()
    noted: str | None = None  # official sentence that calls the two diseases alike


# Words that describe how a sign looks, grouped to one name each (e.g. 하얀·희·흰 → 흰).
# Used only to order diseases of the same part; reviewed relations stay the evidence.
LOOKS = {
    "흰": ("흰", "하얀", "희고", "하얗"), "갈색": ("갈색",), "검은": ("검은", "검게", "흑색"),
    "노란": ("노란", "누렇", "황색"), "회색": ("회색", "잿빛", "회갈색"), "가루": ("가루",),
    "곰팡이": ("곰팡이",), "반점": ("반점", "점무늬"), "겹무늬": ("겹무늬",),
    "모자이크": ("모자이크",), "썩음": ("썩", "물러", "무르"), "시듦": ("시들", "시듦"),
    "떨어짐": ("떨어",), "마름": ("마름", "말라", "마르"), "쪼그라듦": ("쪼그라", "위축"),
    "움푹": ("움푹", "오목"), "테두리": ("테두리",), "구멍": ("구멍", "찢어"),
}


def looks_of(text: str) -> set[str]:
    return {name for name, words in LOOKS.items() if any(word in text for word in words)}


# Where on the plant a sign is seen, from its wording. The first part named wins ('뿌리·땅가
# 줄기' is the root). A sign naming no part ('썩은 부위에 …') compares with any part.
PART_WORDS = {
    "모": ("어린 모", "유묘"), "열매": ("과실", "열매"), "잎": ("잎",),
    "뿌리": ("뿌리", "땅가", "지제"), "줄기": ("줄기", "가지"), "포기": ("포기", "지상부"),
}


def part_of(text: str) -> str | None:
    found = [(text.find(word), part) for part, words in PART_WORDS.items()
             for word in words if word in text]
    return min(found)[1] if found else None


# Colours alone are weak unless both signs are on the same named part.
COLOURS = frozenset({"흰", "갈색", "검은", "노란", "회색"})


def _alike(mine: set[str], theirs: set[str], same_part: bool) -> set[str]:
    """Look words two signs share. A single shared colour counts only when both signs name the
    same part (brown inside a stem vs brown under the stem bark); a sign naming no part needs a
    shared shape (spot, rot, wilting …) or two words."""
    shared = mine & theirs
    return shared if same_part or (shared - COLOURS) or len(shared) >= 2 else set()


def _same_part_looks(mine: Iterable[str], theirs: Iterable[str],
                     labels: dict[str, str]) -> set[str]:
    """Best look-alike sign pair on the same part (2026-12-03: symptoms first, but only on the
    part a person is looking at; white powder on a leaf is not white mould on a fruit). A sign
    naming no part ('썩은 부위에 …') compares with any part."""
    best: set[str] = set()
    for one in mine:
        text = labels.get(one, one)
        part = part_of(text)
        for other in theirs:
            seen = labels.get(other, other)
            there = part_of(seen)
            if part is not None and there is not None and part != there:
                continue
            shared = _alike(looks_of(text), looks_of(seen), part is not None and part == there)
            if len(shared) > len(best):
                best = shared
    return best


def lookalikes(
    crop_id: str,
    relations: Iterable[Relation],
    focus_ids: Collection[str],
    limit: int = 3,
    sign_labels: dict[str, str] | None = None,
    groups: dict[str, str] | None = None,
    noted: dict[frozenset[str], str] | None = None,
) -> list[LookAlike]:
    """Diseases that look like the focus diseases, from the reviewed graph only (0006).

    Similarity is what a person sees, symptoms first: a pair the official text itself calls
    alike (`noted`), then reviewed supporting signs shared with the focus, then diseases of the
    same affected part whose signs look alike on that same part (e.g. a white spot next to white
    powder on leaves), then the same part alone. A group of look-alike diseases (viruses) counts
    once. Diseases sharing no sign, no look on the same part and no part are not look-alikes.
    """
    focus = set(focus_ids)
    signs: dict[str, set[str]] = defaultdict(set)
    parts: dict[str, set[str]] = defaultdict(set)
    for item in _reviewed(relations, crop_id):
        if item.relation == "has_clue" and item.polarity == "support":
            signs[item.candidate_id].add(item.object_id)
        elif item.relation == "applies_to" and item.object_id != crop_id:
            parts[item.candidate_id].add(item.object_id)
    focus_signs = set().union(*(signs[c] for c in focus)) if focus else set()
    focus_parts = set().union(*(parts[c] for c in focus)) if focus else set()
    labels, groups = sign_labels or {}, groups or {}
    focus_groups = {groups[c] for c in focus if c in groups}
    noted = noted or {}

    def looks(candidate: str) -> tuple[str, ...]:
        return tuple(sorted(_same_part_looks(signs[candidate], focus_signs, labels)))

    def noted_for(candidate: str) -> str | None:
        return next((noted[pair] for c in focus
                     if (pair := frozenset((c, candidate))) in noted), None)

    found = []
    for candidate in set(signs) | set(parts):
        if candidate in focus or groups.get(candidate) in focus_groups:
            continue
        shared_signs = signs[candidate] & focus_signs
        shared_parts = parts[candidate] & focus_parts
        said = noted_for(candidate)
        alike = looks(candidate)
        # A sign that looks alike on the same part is enough, even if the reviewed part
        # relations differ (e.g. leaves wilting green vs lower leaves wilting slowly).
        if shared_signs or alike or shared_parts or said:
            found.append(LookAlike(candidate, tuple(sorted(shared_signs)),
                                   tuple(sorted(shared_parts)), groups.get(candidate),
                                   alike, said))
    found.sort(key=lambda item: (item.noted is None, -len(item.shared_signs),
                                 -len(item.similar_looks), -len(item.shared_parts),
                                 item.candidate_id))
    chosen, seen_groups = [], set()
    for item in found:
        if item.group:
            if item.group in seen_groups:
                continue
            seen_groups.add(item.group)
        chosen.append(item)
    return chosen[:limit]


def _known(observations: Iterable[Observation]) -> dict[str, set[ClueState]]:
    known: dict[str, set[ClueState]] = defaultdict(set)
    for observation in observations:
        if observation.state in {"support", "counter"}:
            known[observation.clue_id].add(observation.state)
    return known


def _gate(
    *,
    candidates: tuple[Candidate, ...],
    bad_photo: bool,
    coverage: float,
    settings: GateSettings,
    contradiction: bool,
    photo_mismatch: bool,
    question: Question | None,
) -> GateReason | None:
    if not candidates:
        return "expert_confirmation"
    if bad_photo:
        return "retake_photo"
    if coverage < settings.minimum_coverage and question is not None:
        return "ask_distinguishing_question"
    if contradiction:
        return "conflicting_evidence"
    if photo_mismatch:
        return "confirm_photo_answer"
    if coverage < settings.minimum_coverage or not candidates[0].has_support:
        return "expert_confirmation"
    return None


def rank_candidates(
    crop_id: str,
    relations: Iterable[Relation],
    observations: Iterable[Observation],
    *,
    photos: Iterable[PhotoQuality] = (),
    reviewed_photo_observations: Iterable[Observation] = (),
    asked_question_ids: Collection[str] = (),
    settings: GateSettings = DEFAULT_GATE_SETTINGS,
) -> Ranking:
    """Evaluate observations and return all non-excluded candidates, including held ones."""
    reviewed = _reviewed(relations, crop_id)
    applicable = {
        item.candidate_id
        for item in reviewed
        if item.relation == "applies_to" and item.object_id == crop_id
    }
    clues: dict[str, set[Relation]] = defaultdict(set)
    for item in reviewed:
        if item.relation == "has_clue" and item.candidate_id in applicable:
            clues[item.candidate_id].add(item)

    known = _known(observations)
    present = {clue for clue, states in known.items() if "support" in states}
    excluded = {
        candidate
        for candidate, entries in clues.items()
        if any(item.polarity == "exclude" and item.object_id in present for item in entries)
    }
    remaining = applicable - excluded
    ranked = []
    strong_conflicts = set()
    for candidate in remaining:
        # Deduplicate by clue and direction, even if several passages support the same relation.
        weights: dict[tuple[str, str], int] = {}
        for item in clues[candidate]:
            if item.object_id in present and item.polarity in {"support", "counter"}:
                key = (item.object_id, item.polarity)
                weights[key] = max(weights.get(key, 0), item.strength or 1)
        positive = [weight for (_, polarity), weight in weights.items() if polarity == "support"]
        negative = [weight for (_, polarity), weight in weights.items() if polarity == "counter"]
        if min(max(positive, default=0), max(negative, default=0)) >= (
            settings.strong_evidence_strength
        ):
            strong_conflicts.add(candidate)
        ranked.append(Candidate(candidate, sum(positive) - sum(negative), bool(positive)))
    candidates = tuple(
        sorted(ranked, key=lambda item: (-item.score, not item.has_support, item.id))
    )

    top = {item.id for item in candidates if item.score == candidates[0].score}
    # A clue shared with identical polarity by every remaining candidate does not distinguish them.
    relevant = {item.object_id for candidate in top for item in clues[candidate]}
    signatures: dict[str, set[tuple[str, str]]] = defaultdict(set)
    for candidate in remaining:
        for item in clues[candidate]:
            if item.polarity is not None:
                signatures[item.object_id].add((candidate, item.polarity))
    distinguishing = {
        clue
        for clue in relevant
        if len(remaining) > 1
        and (
            {candidate for candidate, _ in signatures[clue]} != remaining
            or len({polarity for _, polarity in signatures[clue]}) > 1
        )
    }
    required = distinguishing or relevant
    assessed = {clue for clue, states in known.items() if len(states) == 1}
    missing = required - assessed
    coverage = len(required & assessed) / len(required) if required else 0.0
    contradiction = bool(strong_conflicts & top) or any(
        len(known.get(item.object_id, ())) > 1 for entries in clues.values() for item in entries
    )
    photo_known = _known(reviewed_photo_observations)
    photo_mismatches = {
        clue
        for clue in relevant & assessed
        if clue in photo_known and photo_known[clue] != known[clue]
    }
    parts = {
        item.object_id
        for item in reviewed
        if item.candidate_id in top and item.relation == "applies_to" and item.object_id != crop_id
    }
    photo_qualities: dict[str, set[str]] = defaultdict(set)
    for photo in photos:
        photo_qualities[photo.part_id].add(photo.quality)
    bad_photo = any(
        "ok" not in qualities for part, qualities in photo_qualities.items() if part in parts
    )
    question = next_question(crop_id, reviewed, remaining, asked_question_ids)
    reason = _gate(
        candidates=candidates,
        bad_photo=bad_photo,
        coverage=coverage,
        settings=settings,
        contradiction=contradiction,
        photo_mismatch=bool(photo_mismatches),
        question=question,
    )
    return Ranking(
        candidates,
        tuple(sorted(excluded)),
        tuple(sorted(missing)),
        coverage,
        "held" if reason else "shown",
        reason,
        question if reason == "ask_distinguishing_question" else None,
        tuple(sorted(photo_mismatches)),
    )
