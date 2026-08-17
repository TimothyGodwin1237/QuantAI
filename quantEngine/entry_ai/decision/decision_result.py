from dataclasses import dataclass

@dataclass(frozen=True)
class DecisionResult:
    decision: str
    selected_class: str | None
    selected_probability: float
    opposing_probability: float
    no_trade_probability: float
    probability_margin: float
    confidence_passed: bool
    margin_passed: bool
