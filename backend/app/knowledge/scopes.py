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
    # "analysis": the disease the service checks for. "comparison": a look-alike kept only so
    # official text can be compared and distinguishing questions can cite it. Never a diagnosis.
    role: str = "analysis"


SCOPES: tuple[Scope, ...] = (
    Scope("고추", "pepper", "탄저병", "anthracnose", "D00000195", True),
    # 2026-11-22 user decision: first look-alike for pepper anthracnose, from the D4 file's
    # rows that name 고추 (stem near the soil vs. fruit). NCPMS key not confirmed yet.
    Scope("고추", "pepper", "역병", "phytophthora-blight", "D00000198", True, role="comparison"),
)


def enabled_scopes() -> tuple[Scope, ...]:
    return tuple(scope for scope in SCOPES if scope.enabled)


def find_scope(crop: str, topic: str) -> Scope | None:
    return next((s for s in enabled_scopes() if s.crop == crop and s.topic == topic), None)


def scopes_for_crop(crop: str | None) -> tuple[Scope, ...]:
    """Analysis scopes first, then comparison scopes, for one crop."""
    found = [scope for scope in enabled_scopes() if scope.crop == crop]
    return tuple(sorted(found, key=lambda scope: scope.role != "analysis"))


def comparisons_for(scope: Scope) -> tuple[Scope, ...]:
    return tuple(
        other for other in enabled_scopes()
        if other.crop == scope.crop and other.role == "comparison"
    )


def enabled_crops() -> tuple[str, ...]:
    return tuple(dict.fromkeys(scope.crop for scope in enabled_scopes()))
