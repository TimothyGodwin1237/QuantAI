import numpy as np

from entry_ai.labeling.label_config import CALL, PUT, NO_TRADE
from entry_ai.decision.decision_config import DecisionConfig
from entry_ai.decision.decision_result import DecisionResult

def decide_from_probabilities(probabilities: np.ndarray, config: DecisionConfig) -> DecisionResult:
    """
    Deterministically translates a 3-class probability array [CALL, PUT, NO_TRADE]
    into a trading decision based on the provided configuration.
    """
    if not isinstance(probabilities, np.ndarray):
        raise ValueError("probabilities must be a numpy array")
    if not isinstance(config, DecisionConfig):
        raise ValueError("config must be an instance of DecisionConfig")
        
    if probabilities.ndim != 1 or probabilities.shape[0] != 3:
        raise ValueError("probabilities must contain exactly 3 values")
    if not np.isfinite(probabilities).all():
        raise ValueError("probabilities must be finite")
    if np.any(probabilities < 0) or np.any(probabilities > 1):
        raise ValueError("probabilities must be between 0 and 1")
        
    if not np.isclose(probabilities.sum(), 1.0, rtol=0.0, atol=1e-6):
        raise ValueError("probabilities must sum to 1")
        
    p_call = float(probabilities[0])
    p_put = float(probabilities[1])
    p_no_trade = float(probabilities[2])
    
    if p_call >= p_put:
        direction = CALL
        dir_prob = p_call
        opp_prob = p_put
    else:
        direction = PUT
        dir_prob = p_put
        opp_prob = p_call
        
    margin = dir_prob - opp_prob
    
    conf_passed = dir_prob >= config.minimum_direction_probability
    margin_passed = margin >= config.minimum_probability_margin
    
    if conf_passed and margin_passed:
        final_decision = direction
        selected_class = direction
    else:
        final_decision = NO_TRADE
        selected_class = None
        
    return DecisionResult(
        decision=final_decision,
        selected_class=selected_class,
        selected_probability=dir_prob,
        opposing_probability=opp_prob,
        no_trade_probability=p_no_trade,
        probability_margin=margin,
        confidence_passed=conf_passed,
        margin_passed=margin_passed
    )
