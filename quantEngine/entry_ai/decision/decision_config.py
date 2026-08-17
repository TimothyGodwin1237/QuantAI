from dataclasses import dataclass

@dataclass(frozen=True)
class DecisionConfig:
    minimum_direction_probability: float
    minimum_probability_margin: float

    def __post_init__(self):
        import math
        if not math.isfinite(self.minimum_direction_probability):
            raise ValueError("minimum_direction_probability must be finite")
        if not math.isfinite(self.minimum_probability_margin):
            raise ValueError("minimum_probability_margin must be finite")
        if not (0 < self.minimum_direction_probability <= 1):
            raise ValueError("minimum_direction_probability must be in (0, 1]")
        if not (0 <= self.minimum_probability_margin <= 1):
            raise ValueError("minimum_probability_margin must be in [0, 1]")
