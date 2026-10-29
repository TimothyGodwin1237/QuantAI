from dataclasses import dataclass, field
from entry_ai.labeling.breakout import BreakoutConfig


@dataclass(frozen=True)
class TrainingConfig:
    symbol: str = "NIFTY"
    direction_architecture: str = "direct"
    labels: BreakoutConfig = field(default_factory=lambda: BreakoutConfig(
        horizon=24, lookback=5, minimum_move=.0008, atr_multiple=1.75,
        outcome="first_passage"))
    policy_profile: str = "setup_sniper"
    minimum_setup_strength: float = .75
    max_extension_from_vwap_atr: float = 6.
    max_consecutive_bars: int = 6
    # Predeclared supervision candidates: selected on 2025, never 2026.
    label_candidates: tuple = tuple(
        dict(horizon=horizon, lookback=5, minimum_move=minimum_move,
             atr_multiple=atr_multiple, outcome="first_passage")
        for horizon in (16, 20, 24, 30)
        for atr_multiple in (1., 1.25, 1.5, 1.75)
        for minimum_move in (.0004, .0005, .0006, .0008)
    )
    train_start: str = "2020-01-01T00:00:00+05:30"
    # Preserve historical chronological partitions, with a full horizon purge.
    train_end: str = "2024-12-31T15:30:00+05:30"
    model_fit_end: str = "2023-12-31T15:30:00+05:30"
    calibration_start: str = "2024-01-01T09:15:00+05:30"
    validation_start: str = "2025-01-01T09:15:00+05:30"
    validation_end: str = "2025-12-31T15:30:00+05:30"
    test_start: str = "2026-01-01T09:15:00+05:30"
    test_end: str = "2026-12-31T15:30:00+05:30"
    model_candidates: tuple = ((2, 180), (3, 180))
    output_dir: str = "artifacts/entry_ai"

    def __post_init__(self):
        if self.direction_architecture not in {"direct", "continuation"}:
            raise ValueError("direction_architecture must be direct or continuation")
    
    # OLD
    # train_end: str = "2024-08-07T06:39:00Z"
    # validation_start: str = "2024-08-07T07:10:00Z"
    # validation_end: str = "2025-08-01T05:13:00Z"
    # test_start: str = "2025-08-01T05:44:00Z"
