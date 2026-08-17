from dataclasses import dataclass
from typing import List, Tuple
from entry_ai.decision.decision_config import DecisionConfig

@dataclass(frozen=True)
class TestEvaluationResult:
    selected_config: DecisionConfig
    test_row_count: int
    call_count: int
    put_count: int
    no_trade_count: int
    trade_count: int
    trade_rate: float
    accuracy: float
    macro_f1: float
    precision: float
    recall: float
    call_precision: float
    call_recall: float
    put_precision: float
    put_recall: float
    no_trade_precision: float
    no_trade_recall: float
    directional_accuracy: float
    # Counts refer to model decisions, not ground-truth labels.
    confusion_matrix: Tuple[Tuple[int, ...], ...]

    def __str__(self) -> str:
        cm_str = "\n".join("  [" + " ".join(f"{v:3}" for v in row) + "]" for row in self.confusion_matrix)
        
        return f"""FINAL TEST EVALUATION
---------------------
Test rows: {self.test_row_count}
CALL: {self.call_count}
PUT: {self.put_count}
NO_TRADE: {self.no_trade_count}
Trades: {self.trade_count}
Trade rate: {self.trade_rate:.4f}

Accuracy: {self.accuracy:.4f}
Macro F1: {self.macro_f1:.4f}
Precision: {self.precision:.4f}
Recall: {self.recall:.4f}

CALL precision: {self.call_precision:.4f}
CALL recall: {self.call_recall:.4f}

PUT precision: {self.put_precision:.4f}
PUT recall: {self.put_recall:.4f}

NO_TRADE precision: {self.no_trade_precision:.4f}
NO_TRADE recall: {self.no_trade_recall:.4f}

Directional Accuracy: {self.directional_accuracy:.4f}

Confusion matrix:
{cm_str}

Decision Config:
minimum_direction_probability: {self.selected_config.minimum_direction_probability}
minimum_probability_margin: {self.selected_config.minimum_probability_margin}
"""
