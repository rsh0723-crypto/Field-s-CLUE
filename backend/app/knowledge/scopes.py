"""Crop and disease pairs the service analyses.

Since 0006 (2026-12-02) every disease NCPMS lists for a crop is analysed. The list is not
written here by hand: `official_passages fetch-ncpms-crop` writes `ncpms-catalog-<crop>.json`
next to the official passage files, and this module reads it. Code elsewhere asks this
registry instead of naming a disease.

Two built-in entries keep the ids of the first reviewed relations (anthracnose and Phytophthora
blight) so existing reviews stay valid. A disease is answered from official text once its
passages are loaded, and judged only once a person has reviewed its relations.
"""

import json
import re
from dataclasses import dataclass
from functools import cache
from pathlib import Path

CATALOG_DIR = Path(__file__).resolve().parents[2] / "data" / "official"
CATALOG_FORMAT = "fields-clue-ncpms-catalog/1"
# Look-alike groups reviewed by a person (0006): {crop: {group: {sickKey: evidence}}}, where the
# evidence names the NCPMS passage that says why the disease belongs. Kept apart from the
# fetched catalog so fetching again never drops them.
GROUPS_PATH = CATALOG_DIR.parent / "knowledge" / "disease-groups.json"
# Other names farmers use (칼라병, 개구리눈무늬병, CMV …) → NCPMS names; for recognising a
# disease in a sentence only, never as judgment evidence.
ALIASES_PATH = CATALOG_DIR.parent / "knowledge" / "disease-aliases.json"
# Insects that carry a virus disease, with the NCPMS passage saying to control them (2026-12-03).
# Not judged (pests are out of the MVP); only their registered products are shown with the virus.
VECTORS_PATH = CATALOG_DIR.parent / "knowledge" / "disease-vectors.json"
# Disease pairs NCPMS text itself calls alike ("역병의 초기 증상과 비슷"); ordering only.
NOTED_LOOKALIKES_PATH = CATALOG_DIR.parent / "knowledge" / "noted-lookalikes.json"
CROP_CODES = {"고추": "pepper"}


@dataclass(frozen=True)
class Scope:
    crop: str  # Korean label stored on farms and in knowledge rows
    crop_code: str  # matches frontend crop codes (frontend/src/components/farm/crops.tsx)
    topic: str  # disease label as official sources name it
    topic_code: str
    ncpms_sick_key: str | None  # NCPMS SVC05 detail key, if one is confirmed
    enabled: bool
    # Diseases that signs cannot tell apart (e.g. pepper viruses) share a group; when the
    # confirmed signs fit only that group, the rule names the group (0006).
    group: str | None = None
    candidate: str | None = None  # knowledge entity id, when it predates the catalog

    @property
    def candidate_id(self) -> str:
        if self.candidate:
            return self.candidate
        return f"CAND_{self.crop_code.upper()}_{self.ncpms_sick_key or self.topic_code}"


BUILT_IN: tuple[Scope, ...] = (
    Scope("고추", "pepper", "탄저병", "anthracnose", "D00000195", True,
          candidate="CAND_PEPPER_ANTHRACNOSE"),
    # 2026-11-22: first look-alike from the D4 file. Analysed like any other disease since 0006.
    Scope("고추", "pepper", "역병", "phytophthora-blight", "D00000198", True,
          candidate="CAND_PEPPER_PHYTOPHTHORA"),
)


def read_groups(path: Path) -> dict[tuple[str, str], str]:
    """(crop, sickKey) → group name. Each member names the NCPMS passage that puts it in the
    group (format 2); a member without a cited passage is not read."""
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    found = {}
    for crop, groups in data.get("groups", {}).items():
        for group, members in groups.items():
            for key, evidence in members.items():
                if isinstance(evidence, dict) and evidence.get("passage_id"):
                    found[(crop, key)] = group
    return found


def read_catalog(path: Path) -> list[Scope]:
    """Scopes from one crop catalog file; a malformed file is an error, not an empty list."""
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("format") != CATALOG_FORMAT or not isinstance(data.get("diseases"), list):
        raise ValueError(f"{path.name}: NCPMS 병 목록 형식이 아닙니다.")
    crop = str(data["crop"]).strip()
    code = CROP_CODES.get(crop)
    if not code:
        raise ValueError(f"{path.name}: CROP_CODES에 없는 작물입니다: {crop}")
    found = []
    for item in data["diseases"]:
        name, key = str(item["sickNameKor"]).strip(), str(item["sickKey"]).strip()
        group = str(item.get("group") or "").strip() or None
        found.append(Scope(crop, code, name, key.lower(), key, True, group))
    return found


def _merge(built_in: tuple[Scope, ...], catalog: list[Scope]) -> tuple[Scope, ...]:
    merged = list(built_in)
    for scope in catalog:
        same = next((i for i, s in enumerate(merged)
                     if s.crop == scope.crop and (s.topic == scope.topic
                                                  or s.ncpms_sick_key == scope.ncpms_sick_key)),
                    None)
        if same is None:
            merged.append(scope)
        elif scope.group:
            old = merged[same]
            merged[same] = Scope(old.crop, old.crop_code, old.topic, old.topic_code,
                                 old.ncpms_sick_key, old.enabled, scope.group, old.candidate)
    return tuple(merged)


@cache
def all_scopes(catalog_dir: Path = CATALOG_DIR,
               groups_path: Path = GROUPS_PATH) -> tuple[Scope, ...]:
    """Built-in scopes, then every catalog under the folder (fetched into subfolders too)."""
    groups = read_groups(groups_path)
    catalog = []
    for path in sorted(catalog_dir.rglob("ncpms-catalog-*.json")):
        for scope in read_catalog(path):
            group = groups.get((scope.crop, scope.ncpms_sick_key or ""), scope.group)
            catalog.append(Scope(scope.crop, scope.crop_code, scope.topic, scope.topic_code,
                                 scope.ncpms_sick_key, scope.enabled, group, scope.candidate))
    built_in = tuple(
        Scope(s.crop, s.crop_code, s.topic, s.topic_code, s.ncpms_sick_key, s.enabled,
              groups.get((s.crop, s.ncpms_sick_key or ""), s.group), s.candidate)
        for s in BUILT_IN)
    return _merge(built_in, catalog)


def enabled_scopes() -> tuple[Scope, ...]:
    return tuple(scope for scope in all_scopes() if scope.enabled)


def find_scope(crop: str, topic: str) -> Scope | None:
    return next((s for s in enabled_scopes() if s.crop == crop and s.topic == topic), None)


def scopes_for_crop(crop: str | None) -> tuple[Scope, ...]:
    return tuple(scope for scope in enabled_scopes() if scope.crop == crop)


def disease_names(crop: str | None) -> tuple[str, ...]:
    """Disease names of the crop, longest first so a pattern prefers the full name."""
    return tuple(sorted({s.topic for s in scopes_for_crop(crop)}, key=lambda n: (-len(n), n)))


def name_parts(topic: str) -> list[str]:
    """Names a person may type for one NCPMS disease name: '점무늬병, 흰별무늬병' gives both,
    '토마토반점위조바이러스(TSWV)' gives the Korean name and TSWV."""
    parts = [topic] + [part.strip() for part in re.split(r"[,()]", topic) if part.strip()]
    return list(dict.fromkeys(parts))


@cache
def read_aliases(path: Path = ALIASES_PATH) -> dict[str, dict[str, tuple[str, ...]]]:
    """{crop: {alias: (NCPMS topic, ...)}}."""
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    return {crop: {alias: tuple(entry["topics"]) for alias, entry in names.items()}
            for crop, names in data.get("aliases", {}).items()}


def aliases_for(crop: str | None) -> dict[str, tuple[str, ...]]:
    return read_aliases().get(crop or "", {})


def named_in(text: str, crop: str | None) -> tuple[Scope, ...]:
    """Scopes named in the text: a name part, it without the final 병, or a known alias."""
    topics = {topic for alias, names in aliases_for(crop).items()
              if alias.lower() in text.lower() for topic in names}
    found = []
    for scope in scopes_for_crop(crop):
        if scope.topic in topics:
            found.append(scope)
            continue
        for name in name_parts(scope.topic):
            stem = name[:-1] if name.endswith("병") and len(name) > 2 else ""
            if name in text or (len(stem) >= 2 and stem in text):
                found.append(scope)
                break
    return tuple(found)


def group_of(crop: str, topic: str) -> str | None:
    scope = find_scope(crop, topic)
    return scope.group if scope else None


def enabled_crops() -> tuple[str, ...]:
    return tuple(dict.fromkeys(scope.crop for scope in enabled_scopes()))


@cache
def read_vectors(path: Path = VECTORS_PATH) -> dict[str, dict[str, dict]]:
    """{crop: {vector: {"search_names": [...], "diseases": {sickKey: evidence}}}}."""
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8")).get("vectors", {})


def vector_names(crop: str | None) -> tuple[str, ...]:
    return tuple(read_vectors().get(crop or "", {}))


def vectors_for(crop: str, topic: str) -> list[dict]:
    """Vectors the official text of this disease says to control, each with its passage."""
    scope = find_scope(crop, topic)
    if scope is None:
        return []
    found = []
    for name, entry in read_vectors().get(crop, {}).items():
        evidence = entry.get("diseases", {}).get(scope.ncpms_sick_key or "")
        if evidence and evidence.get("passage_id"):
            found.append({"vector": name, "disease": topic, "passage_id": evidence["passage_id"],
                          "quote": evidence["quote"]})
    return found


@cache
def read_noted_lookalikes(path: Path = NOTED_LOOKALIKES_PATH) -> dict[str, list[dict]]:
    """{crop: [{"diseases": [sickKey, sickKey], "part", "sign", "similar", "difference"}]}."""
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8")).get("lookalikes", {})


def noted_lookalikes(crop: str | None) -> dict[frozenset[str], dict]:
    """Candidate-id pair → the official sentences that call the two diseases alike."""
    by_key = {s.ncpms_sick_key: s.candidate_id for s in scopes_for_crop(crop)}
    found = {}
    for entry in read_noted_lookalikes().get(crop or "", []):
        ids = [by_key.get(key) for key in entry.get("diseases", [])]
        if len(ids) == 2 and all(ids) and entry.get("similar", {}).get("passage_id"):
            found[frozenset(ids)] = entry
    return found
