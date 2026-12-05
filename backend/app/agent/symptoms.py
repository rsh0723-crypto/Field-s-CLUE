"""Symptom check: description (+ photo) → visible signs → person confirms → rules → official steps.

Roles (decision 0003):
- Facts come from loaded official passages, reviewed general actions and the stored forecast.
- Judgement comes from reviewed relations through the rule engine: possible candidates, the
  reason to hold, and the distinguishing question. No disease is confirmed.
- The model only suggests which of the *reviewed* signs the description or photo shows. It
  picks from a numbered list; the person confirms every suggestion before anything is saved.
"""

import base64
import binascii
import logging
import re
from datetime import UTC, datetime
from typing import Literal, Protocol
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, ValidationError
from sqlalchemy import func, insert, select
from sqlalchemy.orm import Session

from app.agent import tools
from app.agent.ask import FORBIDDEN, redact
from app.agent.provider import ProviderError, responses_json
from app.agent.symptom_filters import (
    OTHER_CROP_NOTE,
    colour_conflict,
    everyday_suggest,
    lacks_evidence,
    other_crop,
    part_conflict,
)
from app.cases.models import case_observations, case_photos, case_weather_snapshots, cases
from app.demo_registry import seeded
from app.farm_location import saved_grid
from app.knowledge.actions import PESTICIDE_LOOKUP_URL, get_reviewed_actions
from app.knowledge.models import entities, passages, relations
from app.knowledge.official_passages import API_ENDPOINTS, search_references
from app.knowledge.scopes import find_scope, group_of, noted_lookalikes, vectors_for
from app.models import Farm, Record, StatusChange
from app.rules.candidates import Observation, lookalikes, next_sign
from app.rules.candidates import rank_candidates as apply_rules

logger = logging.getLogger(__name__)
State = Literal["support", "counter", "unknown"]
MAX_TEXT = 300
MAX_IMAGE_BYTES = 1_500_000
NOTICE = (
    "병명은 확인한 단서로 규칙이 정한 '의심'이며 확진이 아니에요. "
    "약제는 농약 등록 정보를 그대로 보여 주며, 사용 전 제품 라벨을 꼭 확인하세요. "
    "번지거나 헷갈리면 농업기술센터에 확인을 요청하세요."
)
GROUP_NOTE = (
    "확인한 단서가 이 묶음의 병들에만 맞아 규칙이 정한 의심이에요. 단서만으로는 묶음 안의 종류를 "
    "나눌 수 없어 종류는 농업기술센터·검사로 확인해요. 확진이 아니에요."
)
JUDGED_NOTE = (
    "확인한 단서가 이 병만 가리켜 규칙이 정한 의심 병명이에요. 확진이 아니에요. "
    "며칠 뒤 같은 부위를 다시 보고, 번지면 농업기술센터에 확인하세요."
)
MIXED_SIGNS = ("확인한 단서가 한 병에 모두 맞지 않아요. 여러 병이 함께 있거나 다른 원인일 수 있어 "
               "판정을 보류해요.")
BLOCKING = {"conflicting_evidence", "confirm_photo_answer", "retake_photo"}
GATE_TEXT = {
    "retake_photo": "사진을 다시 찍으면 더 확인할 수 있어요.",
    "ask_distinguishing_question": "구분 질문에 답하면 더 좁힐 수 있어요.",
    "conflicting_evidence": "서로 맞지 않는 단서가 있어 판단을 보류해요.",
    "confirm_photo_answer": "사진과 답이 달라 확인이 필요해요.",
    "expert_confirmation": "근거가 부족해 전문가 확인이 필요해요.",
}


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Suggested(_Strict):
    clue: int
    state: State
    why: str


class Extraction(_Strict):
    observations: list[Suggested]


PhotoQuality = Literal["clear", "unclear", "not_crop"]


class PhotoExtraction(Extraction):
    """With a photo: also whether the photo can be used and what is visible in it."""
    photo: PhotoQuality = "clear"
    seen: str = ""


def photo_schema() -> dict:
    schema = PhotoExtraction.model_json_schema()
    schema["required"] = list(schema["properties"])  # strict JSON schema: every field required
    for field in schema["properties"].values():
        field.pop("default", None)  # strict structured outputs do not take 'default'
    schema.pop("description", None)
    return schema


PHOTO_NOTE = {
    "unclear": "사진이 흐리거나 멀어서 단서를 확인하기 어려워요. 병든 부위를 가까이, 밝은 곳에서 "
               "다시 찍어 주세요.",
    "not_crop": "{crop} 사진이 아닌 것 같아요. {crop}의 병든 부위를 가까이 찍어 주세요.",
    "no_model": "사진을 AI로 확인하지 못했어요. 본 모습을 문장으로 적어 주시면 문장으로 "
                "살펴볼게요.",
}
# Disease names in what the model says it sees. "병반"(lesion) and "병든"(diseased) are plain
# descriptions used by the official text, so they are allowed (seen with a real model 2026-11-26).
# "병점"(diseased spot) and "병징"(symptom) are plain words too: gpt-4o-mini wrote "잎 병점의
# 가운데가 희고 …" and its right answer was thrown away (pepper-v2 test run, 2026-12-04).
DISEASE_WORD = re.compile(r"탄저|역병|바이러스|병명|병(?![반든들점징])")


def _reject(provider, reason: str) -> None:
    """Note why a model answer was not used (for logs and the photo evaluation)."""
    logger.warning("symptom model answer not used: %s", reason)
    try:
        provider.last_reject = reason
    except AttributeError:
        pass


class SymptomProvider(Protocol):
    def extract(self, payload: dict, image_jpeg_b64: str | None) -> object: ...


INSTRUCTIONS = {
    "v0": (
        "A Korean farmer describes what they see on their crop (named in 'crop'); a photo may be "
        "attached. From the numbered list of visible signs only, return the signs the "
        "description or photo clearly shows (support) or clearly rules out (counter). "
        "Use unknown when unsure. "
        "Give a short Korean reason about what is visible. Never name a disease, pesticide, "
        "dose or interval."
    ),
    "v1": (
        "A Korean farmer describes what they see on their crop (named in 'crop'); a photo may be "
        "attached. From the numbered list of visible signs only, return the signs the "
        "description or photo clearly shows (support) or clearly rules out (counter). "
        "Each sign names a plant part (leaf, fruit, stem, root, seedling or whole plant); mark "
        "support only when the described part matches that sign. Mark support only when the "
        "description says the sign's own feature (its colour, shape, place or smell); a general "
        "word such as wilting, rot or spot alone is not enough, and never add a sign only "
        "because it often comes with another. Pests, physiological disorders (such as sunscald "
        "or blossom-end rot), a healthy plant or work notes match none of the signs: return an "
        "empty list. Use unknown when unsure. "
        "Give a short Korean reason about what is visible. Never name a disease, pesticide, "
        "dose or interval."
    ),
}
PHOTO_INSTRUCTIONS = (
    " A photo is attached; the description may be empty. First judge the photo: 'clear' when "
    "the plant part is visible enough, 'unclear' when blurry, dark or too far, 'not_crop' when "
    "it does not show the crop named in 'crop'. In 'seen' write one short Korean sentence of "
    "what is visible (part, colour, shape) without naming a disease. Only for a clear photo, mark "
    "support or counter for signs the photo clearly shows. Keep 'seen' and the marks consistent: "
    "describe a listed sign as present only when you are sure, and then mark it support. When "
    "you are not sure (for example whether a dark stem is rotten), say so in 'seen' and mark that "
    "sign unknown. Never guess."
)
# Words that make a sentence uncertain or negative; such a description adds no sign.
UNSURE = re.compile(r"않|없|아니|불분명|확실하지|모르|애매|일\s*수|듯|같기도|보기\s*어렵")
SEEN_WHY = "AI가 사진에서 본 문장에 이 단서 표현이 있어요: "
VARIANTS = tuple(INSTRUCTIONS)


class OpenAISymptomProvider:
    def __init__(self, key: str, model: str, variant: str = "v1", vision_model: str = ""):
        self._key, self._model = key, model
        self.vision_model = vision_model or model  # the photo check may use a stronger model
        self._instructions = INSTRUCTIONS[variant]
        self.last_usage: dict = {}

    def extract(self, payload: dict, image_jpeg_b64: str | None) -> object:
        if image_jpeg_b64 is None:
            return responses_json(
                self._key, self._model, self._instructions,
                payload, "symptom_signs", Extraction.model_json_schema(), max_output_tokens=300,
            )
        self.last_usage = {}
        return responses_json(
            self._key, self.vision_model, self._instructions + PHOTO_INSTRUCTIONS,
            payload, "symptom_photo", photo_schema(), max_output_tokens=400,
            image_jpeg_b64=image_jpeg_b64, timeout=45, usage=self.last_usage,
        )


def crop_of(session: Session, farm_id: str) -> tuple[str | None, str | None]:
    crop = session.scalar(select(Farm.crop).where(Farm.id == farm_id))
    return crop, tools.crop_scope(session, crop) if crop else None


def observable_signs(session: Session, crop_id: str | None) -> list[dict]:
    """Signs a person can check: reviewed has_clue objects of this crop, with their passage."""
    if crop_id is None:
        return []
    target = entities.alias("sign")
    rows = session.execute(
        select(target.c.id, target.c.label, passages.c.locator, passages.c.text)
        .select_from(relations)
        .join(target, target.c.id == relations.c.object_id)
        .join(passages, passages.c.id == relations.c.passage_id)
        .where(
            relations.c.scope_crop_id == crop_id,
            relations.c.relation == "has_clue",
            relations.c.review_status == "reviewed",
            target.c.kind == "clue",
            ~seeded("kb_relations", relations.c.id),
            ~seeded("kb_entities", target.c.id),
        )
        .order_by(target.c.id)
    ).mappings()
    signs: dict[str, dict] = {}
    for row in rows:
        signs.setdefault(row["id"], {
            "id": row["id"], "label": row["label"], "locator": row["locator"], "quote": row["text"],
        })
    return list(signs.values())


def _pairs(text: str) -> set[str]:
    letters = re.sub(r"[^0-9A-Za-z가-힣]", "", text)
    return {letters[i:i + 2] for i in range(len(letters) - 1)}


def rule_suggest(text: str, signs: list[dict]) -> list[dict]:
    """Signs whose wording overlaps the description; a starting point the person edits."""
    said = _pairs(text)
    found = []
    for sign in signs:
        label = _pairs(sign["label"])
        if label and len(label & said) / len(label) >= 0.34:
            found.append({"clue_id": sign["id"], "state": "support",
                          "why": "설명에 비슷한 표현이 있어요."})
    return found


def rule_suggest_v1(text: str, signs: list[dict]) -> list[dict]:
    """Label overlap plus operator-written everyday wording (symptom_filters.EVERYDAY)."""
    found = rule_suggest(text, signs)
    return found + with_everyday(text, signs, {f["clue_id"] for f in found})


def suggest(text: str, signs: list[dict], provider: SymptomProvider | None = None,
            image: bytes | None = None, variant: str = "v1", crop: str = "고추") -> dict:
    """Suggested signs for a description: model when available, else rules (both refined in v1).

    Returns {"mode", "suggestions", "note"}; the person confirms every suggestion.
    """
    if variant == "v1" and image is None and other_crop(text, crop):
        return {"mode": "rules", "suggestions": [], "note": OTHER_CROP_NOTE.format(crop=crop),
                "photo": None}
    read = model_read(provider, text, signs, image, crop) if provider and signs else None
    mode, note, photo = "model", None, None
    if read is None:
        mode, found = "rules", None
        if image is not None:
            note = PHOTO_NOTE["no_model"]
    else:
        found, photo = read
        if photo and photo["quality"] != "clear":
            note = PHOTO_NOTE[photo["quality"]].format(crop=crop)
        elif photo and variant == "v1":
            found = found + from_seen(photo["seen"], signs, {f["clue_id"] for f in found})
    if found is None:
        found = rule_suggest_v1(text, signs) if variant == "v1" else rule_suggest(text, signs)
    if variant == "v1" and image is None:
        if mode == "model":
            found = found + with_everyday(text, signs, {f["clue_id"] for f in found})
        found = [f for f in found if not (f["state"] == "support" and dropped(text, f["clue_id"]))]
    return {"mode": mode, "suggestions": found, "note": note, "photo": photo}


EVERYDAY_WHY = "설명에 이 단서를 가리키는 일상 표현이 있어요."


def with_everyday(text: str, signs: list[dict], have: set[str]) -> list[dict]:
    """Signs the model left out although the description uses operator-written everyday wording
    for them (symptom_filters.EVERYDAY; seen in the pepper-v2 practice run 2026-12-04: "꺼진
    동그란 점", "줄기 속도 갈색"). Only those patterns, not the loose wording overlap; the person
    still confirms each one."""
    return [{"clue_id": clue, "state": "support", "why": EVERYDAY_WHY}
            for clue in everyday_suggest(text, {s["id"] for s in signs}) if clue not in have]


def dropped(text: str, clue: str) -> bool:
    """A typed (or model-written) sentence does not keep this sign: another part, the other
    colour, or the sign's own feature is never said (symptom_filters)."""
    return part_conflict(text, clue) or colour_conflict(text, clue) or lacks_evidence(text, clue)


def from_seen(seen: str, signs: list[dict], have: set[str]) -> list[dict]:
    """Signs the model described in its own words but did not mark (seen with real photos:
    "줄기가 짙은 회갈색으로 썩어가고 있음" with no sign marked). The same wording rules as for a
    typed description map the sentence to listed signs; the person still confirms each one."""
    extra = []
    if UNSURE.search(seen):
        return extra  # "썩었는지 확실하지 않음", "반점은 없다": the model was not sure
    for item in rule_suggest_v1(seen, signs):
        clue = item["clue_id"]
        if clue in have or dropped(seen, clue):
            continue
        extra.append({"clue_id": clue, "state": "support", "why": SEEN_WHY + seen})
    return extra


def model_suggest(provider: SymptomProvider, text: str, signs: list[dict],
                  image: bytes | None) -> list[dict] | None:
    result = model_read(provider, text, signs, image)
    return None if result is None else result[0]


def model_read(provider: SymptomProvider, text: str, signs: list[dict],
               image: bytes | None, crop: str = "고추") -> tuple[list[dict], dict | None] | None:
    """Model suggestions (and, with a photo, its quality and what is visible); None = unusable."""
    # The crop name is generic (no farm name or place); the model reads which crop to expect.
    payload = {"crop": crop, "description": redact(text),
               "signs": [{"n": i, "label": s["label"]} for i, s in enumerate(signs)]}
    encoded = base64.b64encode(image).decode() if image else None
    try:
        raw = provider.extract(payload, encoded)
        parsed = (PhotoExtraction if image else Extraction).model_validate(raw)
    except ProviderError as error:
        logger.warning("symptom model unavailable: %s", error.detail or "unknown")
        return None
    except (ValidationError, ValueError, TypeError):
        return _reject(provider, "답 형식이 약속과 다름")
    photo = None
    if isinstance(parsed, PhotoExtraction):
        described = parsed.seen.strip()[:120]
        if FORBIDDEN.search(described) or DISEASE_WORD.search(described):
            return _reject(provider, f"사진 설명에 병명·금지어: {described}")
        photo = {"quality": parsed.photo, "seen": described}
        if parsed.photo != "clear":
            return [], photo
    found, seen = [], set()
    for item in parsed.observations:
        why = item.why.strip()[:120]
        if not 0 <= item.clue < len(signs):
            return _reject(provider, "목록에 없는 단서 번호")
        if item.clue in seen:
            return _reject(provider, "같은 단서를 두 번 고름")
        if FORBIDDEN.search(why) or DISEASE_WORD.search(why):
            return _reject(provider, f"제안 이유에 병명·금지어: {why}")
        seen.add(item.clue)
        found.append({"clue_id": signs[item.clue]["id"], "state": item.state, "why": why})
    return found, photo


def decode_image(value: str | None) -> bytes | None:
    if not value:
        return None
    try:
        raw = base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError):
        raise ValueError("사진 데이터를 읽지 못했어요.") from None
    if len(raw) > MAX_IMAGE_BYTES or not raw.startswith(b"\xff\xd8"):
        raise ValueError("사진은 1.5MB 이하 JPEG여야 해요.")
    return raw


def assess(session: Session, farm_id: str, crop_id: str | None,
           observations: list[dict], answered: set[str] | None = None) -> dict:
    """Rule result for confirmed observations, with linked conditions and official steps."""
    signs = {s["id"]: s for s in observable_signs(session, crop_id)}
    usable = [o for o in observations if o["clue_id"] in signs]
    knowledge = tools.reviewed_relations(session, crop_id) if crop_id else []
    ranking = apply_rules(crop_id or "", knowledge,
                          (Observation(o["clue_id"], o["state"]) for o in usable))
    labels = dict(session.execute(select(entities.c.id, entities.c.label)).all())
    candidates = [
        {"id": c.id, "label": labels.get(c.id, c.id), "has_support": c.has_support}
        for c in ranking.candidates
    ]
    context = tools.get_farm_context(session, farm_id)
    weather = tools.get_weather_summary(session, context["grid"])
    crop = labels.get(crop_id or "", "")
    judgment = with_cause(session, judge(ranking, knowledge, usable, labels, signs, crop),
                          crop_id)
    # Focus: the suspected disease (or a group's members), else the diseases that fit every
    # seen sign. Look-alikes come from the reviewed graph (shared signs, then the same part).
    present = {o["clue_id"] for o in usable if o["state"] == "support"}
    fitting = covering(knowledge, [c for c in ranking.candidates if c.has_support], present)
    by_id = {c["id"]: c for c in candidates}
    if judgment["status"] == "suspected":
        focus = judgment.get("ids") or [judgment["id"]]
    else:
        focus = [c.id for c in fitting]
    groups = {c.id: g for c in ranking.candidates
              if (g := group_of(crop, labels.get(c.id, c.id)))}
    noted = noted_lookalikes(crop)
    said = {pair: entry["similar"]["quote"] for pair, entry in noted.items()}

    def official_note(candidate: str) -> dict | None:
        entry = next((noted[pair] for c in focus
                      if (pair := frozenset((c, candidate))) in noted), None)
        if entry is None:
            return None
        return {"part": entry.get("part"), "sign": entry.get("sign"),
                "similar": entry["similar"], "difference": entry.get("difference")}

    similar = [{"id": item.candidate_id, "label": labels.get(item.candidate_id, item.candidate_id),
                "shared_signs": [labels.get(x, x) for x in item.shared_signs],
                "shared_parts": [labels.get(x, x) for x in item.shared_parts],
                "group": item.group, "similar_looks": list(item.similar_looks),
                "noted": official_note(item.candidate_id) if item.noted else None}
               for item in lookalikes(crop_id or "", knowledge, focus, sign_labels=labels,
                                      groups=groups, noted=said)] if focus else []
    focus_rows = [by_id[c] for c in focus if c in by_id]
    shown = focus_rows + [by_id[s["id"]] for s in similar if s["id"] in by_id]
    care = shown[:6]
    return {
        "judgment": judgment,
        "outcome": ranking.outcome,
        "gate_reason": ranking.gate_reason,
        "gate_text": GATE_TEXT.get(ranking.gate_reason or "", ""),
        "candidates": candidates,
        # Diseases that fit every seen sign (what '함께 볼 가능성' lists), and symptom look-alikes.
        "possible": [by_id[c.id] for c in fitting if c.id in by_id],
        "lookalikes": similar,
        "question": (
            {"id": ranking.question.id, "label": labels.get(ranking.question.id, "")}
            if ranking.question else None
        ),
        # Asked only while the judgment is held between diseases; answers become observations.
        # Also inside a suspected group (e.g. viruses), when a sign can still tell members apart.
        "next_sign": (narrowing(knowledge, crop_id, ranking, usable, answered or set(), labels)
                      if judgment["status"] == "held" or judgment.get("kind") == "group"
                      else None),
        # Similar-weather alerts compare forecasts at the farm's own saved location only.
        "has_location": saved_grid(session, farm_id) is not None,
        "observations": [
            {**o, "label": signs[o["clue_id"]]["label"]} for o in usable
        ],
        "conditions": linked_conditions(session, crop_id, [c["id"] for c in shown]),
        "weather": weather | {"note": "저장된 단기예보 요약이에요. 공식 발병 예측이 아니에요."},
        "steps": official_steps(session, care, crop),
        "compare": compare(knowledge, shown, labels, present),
        "pesticide_lookup_url": PESTICIDE_LOOKUP_URL,
        # Insects the official text says carry the suspected virus; their registered products
        # are shown next to the disease's own (2026-12-03). Never judged, never chosen.
        "vectors": vector_rows(crop, judgment),
        # Held: every disease that has at least one confirmed sign, one row each (a group such as
        # 바이러스병 as one row), to look at one by one (user decision 2026-12-05). Not a judgment.
        "to_view": (to_view(session, knowledge, ranking, present, labels, signs, crop, crop_id)
                    if judgment["status"] == "held" else []),
        "notice": NOTICE,
        "reviewed_relation_count": len(knowledge),
    }


VIEW_NOTE = ("판정이 아니라 살펴볼 후보예요. 맞는 단서와 안 맞는 단서를 보고, 더 확인해 한 병으로 "
             "좁혀지면 의심 병명을 보여 드려요.")


def to_view(session: Session, knowledge, ranking, present: set[str], labels: dict,
            signs: dict, crop: str, crop_id: str | None, limit: int = 6) -> list[dict]:
    """While held: each disease (or group) with a confirmed sign, shaped like a suspected
    judgment (label, members, matched signs, cause, care, vectors) so the screen can show the
    same view for whichever the person opens. Most matched signs first; nothing is judged."""
    rows: dict[str, dict] = {}
    for candidate in ranking.candidates:
        if not candidate.has_support:
            continue
        label = labels.get(candidate.id, candidate.id)
        group = group_of(crop, label)
        row = rows.setdefault(group or label, {"label": group or label, "ids": [], "members": [],
                                               "kind": "group" if group else "disease"})
        row["ids"].append(candidate.id)
        if group:
            row["members"].append(label)
    views = []
    for row in rows.values():
        ids = set(row["ids"])
        matched = _basis(knowledge, ids, present, signs)
        owned = {r.object_id for r in knowledge if r.candidate_id in ids
                 and r.relation == "has_clue" and r.polarity == "support"}
        views.append({
            "id": row["ids"][0], "ids": sorted(ids), "label": row["label"], "kind": row["kind"],
            "members": row["members"], "title": f"{row['label']} · 살펴볼 후보",
            "matched": matched,
            "unmatched": sorted(signs[c]["label"] for c in present - owned if c in signs),
            "seen": len(present), "note": VIEW_NOTE,
            "cause": cause_steps(session, row["label"], crop_id, sorted(ids)),
            "steps": official_steps(session, [{"id": i, "label": labels.get(i, i)}
                                              for i in sorted(ids)], crop),
            "vectors": vector_rows(crop, {"status": "suspected", "label": row["label"],
                                          "members": row["members"]}),
        })
    views.sort(key=lambda v: (-len(v["matched"]), v["label"]))
    return views[:limit]


def vector_rows(crop: str, judgment: dict) -> list[dict]:
    """{vector, diseases, sources} for each insect the suspected disease's text names."""
    if judgment.get("status") != "suspected":
        return []
    topics = judgment.get("members") or [judgment.get("label", "")]
    by_vector: dict[str, dict] = {}
    for topic in topics:
        for item in vectors_for(crop, topic):
            row = by_vector.setdefault(item["vector"], {"vector": item["vector"],
                                                        "diseases": [], "sources": []})
            row["diseases"].append(topic)
            row["sources"].append({"disease": topic, "passage_id": item["passage_id"],
                                   "quote": item["quote"]})
    return list(by_vector.values())


# Plain-language "why" for a suspected disease. Each step is written from, and shown with, the
# loaded official passage it summarizes; a step whose passage is not loaded is left out.
CAUSES = {
    "탄저병": [
        ("균이 숨어 있어요", "병든 종자·부위",
         "병든 종자나 지난해 병든 고추·부위에 남은 균이 겨울을 나고 시작점이 돼요.",
         ["SVC05 sickKey D00000195 · 발생생태(developmentCondition) · 문단 1"]),
        ("비·바람에 퍼져요", "장마철 비·바람",
         "장마철 비와 바람에 포자가 튀어 옆 열매로 옮겨 가요. 하우스보다 노지에서 더 심해요.",
         ["SVC05 sickKey D00000195 · 발생생태(developmentCondition) · 문단 3",
          "SVC05 sickKey D00000195 · 발생생태(developmentCondition) · 문단 2"]),
        ("이럴 때 많이 생겨요", "따뜻하고 비 많은 7~9월",
         "따뜻하고 비가 많은 7~9월, 특히 수확기에 많이 생겨요.",
         ["D4 정렬번호 48 · 탄저병 · 등록일자 2014-05-26 · 특징",
          "SVC05 sickKey D00000195 · 발생생태(developmentCondition) · 문단 4"]),
    ],
    "역병": [
        ("흙 속에 균이 있어요", "병든 포기·흙",
         "병든 포기에 남은 균이 겨울을 나고, 대부분 흙에서 옮아와요.",
         ["NCPMS 병해충 상세(웹) D00000198 · 발생환경 · 문단 1"]),
        ("물이 고이면 번져요", "과습·물 빠짐 불량",
         "흙이 오래 축축하거나 물 빠짐이 나쁘고 물에 잠기면 심해져요. "
         "같은 밭에 이어 지으면 더 많아요.",
         ["NCPMS 병해충 상세(웹) D00000198 · 발생환경 · 문단 1",
          "D4 정렬번호 14 · 역병 · 등록일자 2014-07-15 · 특징"]),
        ("장마철에 많아요", "6~9월 장마철",
         "노지에서는 6월 초순부터 생기고 장마철에 퍼져 8~9월에 가장 심해요.",
         ["NCPMS 병해충 상세(웹) D00000198 · 발생환경 · 문단 1"]),
    ],
}
WEATHER_NOTE = (
    "날씨 중에서는 비가 공식 자료에 나온 원인이에요. 기록하면 그날 비·기온·습도 예보를 함께 "
    "저장하고, 비슷한 날씨가 다시 예보되면 알려 드려요(내 기록 기반 비교, 공식 예측 아님)."
)


FALLBACK_WEATHER_NOTE = (
    "기록하면 그날 비·기온·습도 예보를 함께 저장하고, 비슷한 날씨가 다시 예보되면 알려 드려요"
    "(내 기록 기반 비교, 공식 예측 아님)."
)


def reviewed_causes(session: Session, crop_id: str | None, candidate_ids: list[str]) -> list:
    """Up to three cause steps from reviewed risk conditions, each shown with its passage."""
    steps = []
    for row in linked_conditions(session, crop_id, candidate_ids):
        if any(step["title"] == row["condition"] for step in steps):
            continue
        steps.append({"title": row["condition"], "short": "공식 원문에 나온 조건",
                      "text": row["text"],
                      "sources": [{"locator": row["locator"], "text": row["text"]}]})
    return steps[:3]


def cause_steps(session: Session, label: str, crop_id: str | None = None,
                candidate_ids: list[str] | None = None) -> dict | None:
    """Hand-written plain steps where they exist (anthracnose, blight), else reviewed conditions."""
    if label not in CAUSES:
        steps = reviewed_causes(session, crop_id, candidate_ids or [])
        return {"steps": steps, "weather_note": FALLBACK_WEATHER_NOTE} if steps else None
    steps = []
    for title, short, text, locators in CAUSES.get(label, []):
        found = session.execute(
            select(passages.c.locator, passages.c.text).where(passages.c.locator.in_(locators))
        ).all()
        found = sorted(found, key=lambda row: locators.index(row.locator))
        if found:
            steps.append({"title": title, "short": short, "text": text,
                          "sources": [{"locator": row.locator, "text": row.text} for row in found]})
    return {"steps": steps, "weather_note": WEATHER_NOTE} if steps else None


def _basis(knowledge, ids: set[str], present: set[str], signs: dict) -> list[str]:
    return sorted({
        signs[r.object_id]["label"] for r in knowledge
        if r.candidate_id in ids and r.relation == "has_clue"
        and r.polarity == "support" and r.object_id in present
    })


def covering(knowledge, candidates: list, present: set[str]) -> list:
    """Candidates whose reviewed supporting signs include every sign seen."""
    signs: dict[str, set[str]] = {}
    for r in knowledge:
        if r.relation == "has_clue" and r.polarity == "support":
            signs.setdefault(r.candidate_id, set()).add(r.object_id)
    return [c for c in candidates if present <= signs.get(c.id, set())]


def group_members(knowledge, candidates: list, present: set[str], labels: dict,
                  crop: str) -> list:
    """Candidates of one group when no single disease has every sign seen, but every sign belongs
    only to diseases of that group (user decision 2026-12-04: 잎 쪼그라듦 + 새순 괴사 are signs of
    different pepper viruses, so 바이러스병 의심). Empty when any sign points outside the group."""
    owners: dict[str, set[str]] = {}
    for r in knowledge:
        if r.relation == "has_clue" and r.polarity == "support":
            owners.setdefault(r.object_id, set()).add(r.candidate_id)
    if not present or any(not owners.get(sign) for sign in present):
        return []
    involved = set().union(*(owners[sign] for sign in present))
    groups = {group_of(crop, labels.get(i, i)) for i in involved}
    if len(groups) != 1 or None in groups:
        return []
    return [c for c in candidates if c.id in involved]


def narrowing(knowledge, crop_id: str | None, ranking, usable: list[dict],
              answered: set[str], labels: dict) -> dict | None:
    """One sign to ask next when the seen signs still fit several diseases (rules, not AI)."""
    present = {o["clue_id"] for o in usable if o["state"] == "support"}
    fitting = covering(knowledge, [c for c in ranking.candidates if c.has_support], present)
    asked = answered | {o["clue_id"] for o in usable}
    found = next_sign(crop_id or "", knowledge, [c.id for c in fitting], asked)
    if found is None:
        return None
    label = labels.get(found.clue_id, found.clue_id)
    return {"id": found.clue_id, "label": label, "question": f"{label}, 이런 모습도 보이나요?",
            "splits": [found.linked_count, found.other_count]}


def judge(ranking, knowledge, usable: list[dict], labels: dict, signs: dict,
          crop: str = "고추") -> dict:
    """Suspected disease name when the confirmed signs point to one candidate only (rules).

    When they fit several diseases that share one group (diseases signs cannot tell apart, such
    as pepper viruses, 0006), the group is the suspected name instead of holding. The same holds
    when the signs belong to different diseases of that one group (group_members).
    """
    supported = [c for c in ranking.candidates if c.has_support]
    if not supported:
        return {"status": "held", "reason": "‘있음’으로 확인한 단서가 없어 병명을 정하지 않았어요."}
    present = {o["clue_id"] for o in usable if o["state"] == "support"}
    # "Points to one disease" (0004): one disease has every sign the person saw (0006 narrowing).
    supported = (covering(knowledge, supported, present)
                 or group_members(knowledge, supported, present, labels, crop))
    if not supported:
        return {"status": "held", "reason": MIXED_SIGNS}
    groups = {group_of(crop, labels.get(c.id, c.id)) for c in supported}
    if len(supported) > 1 and len(groups) == 1 and None not in groups:
        if ranking.gate_reason in BLOCKING:
            return {"status": "held", "reason": GATE_TEXT[ranking.gate_reason]}
        group = next(iter(groups))
        ids = {c.id for c in supported}
        return {"status": "suspected", "kind": "group", "id": supported[0].id,
                "ids": sorted(ids), "label": group, "title": f"{group} 의심",
                "members": [labels.get(c.id, c.id) for c in supported],
                "basis": _basis(knowledge, ids, present, signs), "note": GROUP_NOTE,
                "more": GATE_TEXT.get(ranking.gate_reason or "", "")}
    if len(supported) > 1:
        names = ", ".join(labels.get(c.id, c.id) for c in supported)
        return {"status": "held",
                "reason": f"확인한 단서가 여러 병({names})에 함께 맞아 판정을 보류해요."}
    if ranking.gate_reason in BLOCKING:
        return {"status": "held", "reason": GATE_TEXT[ranking.gate_reason]}
    top = supported[0]
    label = labels.get(top.id, top.id)
    return {"status": "suspected", "kind": "disease", "id": top.id, "label": label,
            "title": f"{label} 의심", "members": [],
            "basis": _basis(knowledge, {top.id}, present, signs), "note": JUDGED_NOTE,
            "more": GATE_TEXT.get(ranking.gate_reason or "", "")}


def with_cause(session: Session, judgment: dict, crop_id: str | None = None) -> dict:
    if judgment.get("status") == "suspected":
        judgment["cause"] = cause_steps(session, judgment["label"], crop_id,
                                        judgment.get("ids") or [judgment["id"]])
    return judgment


def compare(knowledge, candidates: list[dict], labels: dict, present: set[str]) -> dict | None:
    """Side-by-side view of the focus disease and its look-alikes, from reviewed relations only.

    For each: where it mostly appears (applies_to parts), its signs (marked when the person said
    '있음'), its risk conditions; plus the conditions both share. No new facts are written here.
    """
    if len(candidates) < 2:
        return None
    rows = []
    for candidate in candidates[:4]:
        mine = [r for r in knowledge if r.candidate_id == candidate["id"]]
        rows.append({
            "label": candidate["label"],
            "parts": sorted({labels.get(r.object_id, r.object_id) for r in mine
                             if r.relation == "applies_to" and r.object_id.startswith("PART_")}),
            "signs": [{"label": labels.get(r.object_id, r.object_id),
                       "seen": r.object_id in present}
                      for r in sorted(mine, key=lambda r: r.object_id)
                      if r.relation == "has_clue" and r.polarity == "support"],
            "conditions": sorted({labels.get(r.object_id, r.object_id) for r in mine
                                  if r.relation == "risk_condition"}),
        })
    shared = sorted(set(rows[0]["conditions"]) & set(rows[1]["conditions"]))
    return {"candidates": rows, "shared_conditions": shared}


def linked_conditions(
    session: Session, crop_id: str | None, candidate_ids: list[str]
) -> list[dict]:
    """Reviewed risk conditions of the possible candidates, each with its passage."""
    if not crop_id or not candidate_ids:
        return []
    subject, target = entities.alias("subject"), entities.alias("target")
    rows = session.execute(
        select(subject.c.label.label("candidate"), target.c.label.label("condition"),
               passages.c.locator, passages.c.text)
        .select_from(relations)
        .join(subject, subject.c.id == relations.c.subject_id)
        .join(target, target.c.id == relations.c.object_id)
        .join(passages, passages.c.id == relations.c.passage_id)
        .where(
            relations.c.scope_crop_id == crop_id,
            relations.c.relation == "risk_condition",
            relations.c.review_status == "reviewed",
            relations.c.subject_id.in_(candidate_ids),
            ~seeded("kb_relations", relations.c.id),
        )
        .order_by(subject.c.label, target.c.label)
    ).mappings()
    return [dict(row) for row in rows]


def official_steps(session: Session, candidates: list[dict], crop: str = "고추") -> list[dict]:
    """Reviewed general actions, else the official prevention passages, per given candidate."""
    steps = []
    for candidate in candidates:
        actions = get_reviewed_actions(session.connection(), candidate["id"]).actions
        if actions:
            steps += [{"candidate": candidate["label"], "kind": "reviewed_action",
                       "text": a.label, "url": a.source_url} for a in actions]
            continue
        scope = find_scope(crop, candidate["label"])
        if scope is None:
            continue
        found = search_references(session.connection(), "방제방법", limit=4,
                                  crop=scope.crop, topic=scope.topic)
        for item in found["results"]:
            if "방제" not in item["locator"]:
                continue
            url = item["source"]["url"]
            steps.append({"candidate": candidate["label"], "kind": "official_passage",
                          "text": item["text"], "locator": item["locator"],
                          "url": url if url not in API_ENDPOINTS else None})
    return steps


def save(session: Session, farm_id: str, text: str, observations: list[dict], keep_record: bool,
         now: datetime | None = None, pattern: dict | None = None,
         suspected: str | None = None, request_id: str | None = None) -> dict:
    """Store a new case with confirmed observations and the forecast snapshot; optional record."""
    now = now or datetime.now(UTC)
    crop, crop_id = crop_of(session, farm_id)
    labels = {s["id"]: s["label"] for s in observable_signs(session, crop_id)}
    usable = [o for o in observations if o["clue_id"] in labels]
    case_id = str(uuid4())
    session.execute(insert(cases).values(
        id=case_id, farm_id=farm_id, season=f"{now.year} 증상 점검", opened_at=now, status="open",
        client_request_id=request_id,
    ))
    for item in usable:
        session.execute(insert(case_observations).values(
            id=str(uuid4()), case_id=case_id, clue_id=item["clue_id"], state=item["state"],
            source="farmer",
        ))
    record_id = None
    # A photo-only check has no sentence: the record keeps the signs the person confirmed instead,
    # so '기록만 하기' always leaves a record.
    seen = [labels[o["clue_id"]] for o in usable if o["state"] == "support"]
    photo_note = "사진으로 확인한 단서: " + ", ".join(seen) if seen else "사진으로 본 증상"
    notes = text.strip() or photo_note
    if keep_record:
        record = Record(farm_id=farm_id, recorded_on=now.date(), kind="symptom",
                        notes=notes[:2000], status="done")
        session.add(record)
        session.flush()
        session.add(StatusChange(record_id=record.id, status="done", version=1, changed_at=now))
        record_id = record.id
    context = tools.get_farm_context(session, farm_id)
    weather = tools.get_weather_summary(session, context["grid"])
    grid = context["grid"] or (None, None)
    session.execute(insert(case_weather_snapshots).values(
        id=str(uuid4()), case_id=case_id, captured_at=now, grid_nx=grid[0], grid_ny=grid[1],
        issued_at=datetime.fromisoformat(weather["issued_at"]) if weather["issued_at"] else None,
        payload={"events": weather["events"], "official_prediction": False,
                 "source": "stored_forecast", "pattern": pattern, "suspected": suspected,
                 "record_id": record_id},
    ))
    return {"case_id": case_id, "opened_at": now.isoformat(), "record_id": record_id,
            "saved_observations": len(usable),
            "weather_saved": True, "crop": crop, "pattern": pattern, "suspected": suspected}


def saved_by_request(session: Session, farm_id: str, request_id: str | None) -> dict | None:
    """The save made earlier with this request id, in the shape `save` returns."""
    if not request_id:
        return None
    row = session.execute(
        select(cases.c.id, cases.c.opened_at, case_weather_snapshots.c.payload)
        .outerjoin(case_weather_snapshots, case_weather_snapshots.c.case_id == cases.c.id)
        .where(cases.c.farm_id == farm_id, cases.c.client_request_id == request_id)
    ).first()
    if row is None:
        return None
    payload = row.payload or {}
    count = session.scalar(select(func.count()).select_from(case_observations)
                           .where(case_observations.c.case_id == row.id))
    opened = row.opened_at if row.opened_at.tzinfo else row.opened_at.replace(tzinfo=UTC)
    crop, _ = crop_of(session, farm_id)
    return {"case_id": row.id, "opened_at": opened.isoformat(),
            "record_id": payload.get("record_id"), "saved_observations": count,
            "weather_saved": True, "crop": crop, "pattern": payload.get("pattern"),
            "suspected": payload.get("suspected"), "repeated": True}


def sign_view(sign: dict) -> dict:
    return {"id": sign["id"], "label": sign["label"], "locator": sign["locator"],
            "quote": sign["quote"]}



def symptom_cases(session: Session, farm_id: str, limit: int = 20) -> list[dict]:
    """Cases saved by the symptom check (they carry a weather snapshot); synthetic rows excluded."""
    rows = session.execute(
        select(cases.c.id, cases.c.opened_at, case_weather_snapshots.c.payload)
        .join(case_weather_snapshots, case_weather_snapshots.c.case_id == cases.c.id)
        .where(cases.c.farm_id == farm_id, ~seeded("cases", cases.c.id))
        .order_by(cases.c.opened_at.desc())
        .limit(limit)
    ).all()
    labels = dict(session.execute(select(entities.c.id, entities.c.label)).all())
    crop = session.scalar(select(Farm.crop).where(Farm.id == farm_id))
    found = []
    for case_id, opened_at, payload in rows:
        observed = session.execute(
            select(case_observations.c.clue_id, case_observations.c.state)
            .where(case_observations.c.case_id == case_id)
        ).all()
        photos = session.scalar(
            select(func.count()).select_from(case_photos).where(case_photos.c.case_id == case_id)
        )
        payload = payload if isinstance(payload, dict) else {}
        opened = opened_at if opened_at.tzinfo else opened_at.replace(tzinfo=UTC)
        suspected = payload.get("suspected")
        cause = cause_steps(session, suspected) if suspected else None
        sources = list(dict.fromkeys(
            src["locator"] for step in (cause or {}).get("steps", []) for src in step["sources"]))
        found.append({"case_id": case_id, "opened_at": opened.isoformat(), "crop": crop,
                      "suspected": suspected, "pattern": payload.get("pattern"),
                      "signs": [labels.get(c, c) for c, state in observed if state == "support"],
                      "absent": [labels.get(c, c) for c, state in observed if state == "counter"],
                      "photos": photos or 0, "sources": sources[:3]})
    return found
