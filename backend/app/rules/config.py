from dataclasses import dataclass


@dataclass(frozen=True)
class GateSettings:
    # A6 provisional defaults. These values are not disease or weather thresholds.
    minimum_coverage: float = 1.0
    strong_evidence_strength: int = 1

    def __post_init__(self) -> None:
        if not 0 < self.minimum_coverage <= 1:
            raise ValueError("minimum_coverage must be in (0, 1]")
        if self.strong_evidence_strength < 1:
            raise ValueError("strong_evidence_strength must be positive")


DEFAULT_GATE_SETTINGS = GateSettings()
