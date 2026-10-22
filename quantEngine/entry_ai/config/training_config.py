from dataclasses import dataclass, field
from entry_ai.labeling.breakout import BreakoutConfig


@dataclass(frozen=True)
class TrainingConfig:
    symbol: str = "NIFTY"
    labels: BreakoutConfig = field(default_factory=lambda: BreakoutConfig(
        horizon=12, lookback=5, minimum_move=.0006, atr_multiple=1.5,
        outcome="first_passage"))
    policy_profile: str = "active_moves"
    train_start: str = "2020-01-01T00:00:00+05:30"
    # Preserve historical chronological partitions, with a full horizon purge.
    train_end: str = "2024-12-31T15:30:00+05:30"
    validation_start: str = "2025-01-01T09:15:00+05:30"
    validation_end: str = "2025-12-31T15:30:00+05:30"
    test_start: str = "2026-01-01T09:15:00+05:30"
    model_candidates: tuple = ((3, 260), (4, 350), (5, 350))
    output_dir: str = "artifacts/entry_ai"
    
    # OLD
    # train_end: str = "2024-08-07T06:39:00Z"
    # validation_start: str = "2024-08-07T07:10:00Z"
    # validation_end: str = "2025-08-01T05:13:00Z"
    # test_start: str = "2025-08-01T05:44:00Z"
