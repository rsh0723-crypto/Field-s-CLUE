"""Crop and disease pairs the service analyses.

Adding a crop or disease starts here: add a scope, load its reviewed knowledge and official
passages, then enable it. Code elsewhere asks this registry instead of naming a crop.
The MVP enables only open-field pepper anthracnose.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Scope:
    crop: str  # Korean label stored on farms and in knowledge rows
    crop_code: str  # matches frontend crop codes (frontend/src/components/farm/crops.tsx)
    topic: str  # disease label as official sources name it
    topic_code: str
    ncpms_sick_key: str | None  # NCPMS SVC05 detail key, if one is confirmed
    enabled: bool


SCOPES: tuple[Scope, ...] = (
    Scope("고추", "pepper", "탄저병", "anthracnose", "D00000195", True),
)


def enabled_scopes() -> tuple[Scope, ...]:
    return tuple(scope for scope in SCOPES if scope.enabled)


def find_scope(crop: str, topic: str) -> Scope | None:
    return next((s for s in enabled_scopes() if s.crop == crop and s.topic == topic), None)


def scopes_for_crop(crop: str | None) -> tuple[Scope, ...]:
    return tuple(scope for scope in enabled_scopes() if scope.crop == crop)


def enabled_crops() -> tuple[str, ...]:
    return tuple(dict.fromkeys(scope.crop for scope in enabled_scopes()))
