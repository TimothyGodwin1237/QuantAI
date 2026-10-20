from dataclasses import dataclass, field
from entry_ai.labeling.breakout import BreakoutConfig


@dataclass(frozen=True)
class TrainingConfig:
    symbol: str = "NIFTY"
    labels: BreakoutConfig = field(default_factory=BreakoutConfig)
    # Preserve historical chronological partitions, with a full horizon purge.
    train_end: str = "2024-08-07T06:39:00Z"
    validation_start: str = "2024-08-07T07:10:00Z"
    validation_end: str = "2025-08-01T05:13:00Z"
    test_start: str = "2025-08-01T05:44:00Z"
    model_candidates: tuple = ((2, 180), (3, 180), (2, 260), (3, 260))
    output_dir: str = "artifacts/entry_ai"
