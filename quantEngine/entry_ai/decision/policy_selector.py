import numpy as np
from typing import List, Dict, Any
from dataclasses import dataclass
from sklearn.metrics import f1_score
import pandas as pd
import xgboost as xgb

from entry_ai.labeling.label_config import CALL, PUT, NO_TRADE
from entry_ai.preprocessing.training_preprocessor import PreprocessedDataset
from entry_ai.training.model_artifact import ModelArtifact
from entry_ai.decision.decision_config import DecisionConfig

@dataclass(frozen=True)
class PolicySelectionResult:
    selected_config: DecisionConfig
    validation_metrics: Dict[str, Any]
    candidate_results: List[Dict[str, Any]]
    selection_criteria: Dict[str, Any]

def default_candidate_configs() -> List[DecisionConfig]:
    """
    Generates the standard grid of candidate policies.
    Direction prob: 0.50 to 0.90 (step 0.05)
    Margin: 0.00 to 0.30 (step 0.05)
    """
    configs = []
    for dp in np.arange(0.50, 0.95, 0.05):
        for m in np.arange(0.00, 0.35, 0.05):
            configs.append(DecisionConfig(
                minimum_direction_probability=round(float(dp), 2),
                minimum_probability_margin=round(float(m), 2)
            ))
    return configs

def select_decision_policy(
    model_artifact: ModelArtifact,
    preprocessed_dataset: PreprocessedDataset,
    candidate_configs: List[DecisionConfig],
    min_trade_rate: float = 0.01
) -> PolicySelectionResult:
    """
    Deterministically selects the optimal decision policy using ONLY validation data.
    """
    if not isinstance(model_artifact, ModelArtifact):
        raise ValueError("model_artifact must be an instance of ModelArtifact")
        
    if not isinstance(model_artifact.model, xgb.XGBClassifier):
        raise ValueError("model_artifact.model must be an XGBClassifier")
        
    if model_artifact.class_names != [CALL, PUT, NO_TRADE]:
        raise ValueError("model_artifact.class_names must be exactly [CALL, PUT, NO_TRADE]")
    if model_artifact.class_to_index != {CALL: 0, PUT: 1, NO_TRADE: 2}:
        raise ValueError("model_artifact.class_to_index mapping is invalid")
    if model_artifact.index_to_class != {0: CALL, 1: PUT, 2: NO_TRADE}:
        raise ValueError("model_artifact.index_to_class mapping is invalid")
        
    if not isinstance(preprocessed_dataset, PreprocessedDataset):
        raise ValueError("preprocessed_dataset must be an instance of PreprocessedDataset")
        
    if not candidate_configs:
        raise ValueError("candidate_configs cannot be empty")
    if not all(isinstance(c, DecisionConfig) for c in candidate_configs):
        raise ValueError("All elements in candidate_configs must be instances of DecisionConfig")
        
    import math
    if not math.isfinite(min_trade_rate) or not (0 < min_trade_rate <= 1):
        raise ValueError("min_trade_rate must be in (0, 1]")
        
    X_val = preprocessed_dataset.X_validation
    y_val = preprocessed_dataset.y_validation
    
    if len(X_val) == 0:
        raise ValueError("Validation dataset is empty")
        
    if not X_val.index.equals(y_val.index):
        raise ValueError("X_validation and y_validation indices do not match")
        
    # Feature contract
    if list(X_val.columns) != model_artifact.feature_names:
        raise ValueError("X_validation columns do not exactly match model_artifact.feature_names")
        
    if not all(pd.api.types.is_numeric_dtype(dt) for dt in X_val.dtypes):
        raise ValueError("X_validation must contain only numeric features")
        
    if X_val.isna().any().any():
        raise ValueError("X_validation contains NaN values")
    if np.isinf(X_val.values).any():
        raise ValueError("X_validation contains Inf values")
        
    # Label contract
    if y_val.isna().any():
        raise ValueError("y_validation contains NaN labels")
    if not y_val.isin([CALL, PUT, NO_TRADE]).all():
        raise ValueError("y_validation contains invalid labels")
        
    # Generate probabilities EXACTLY ONCE
    model = model_artifact.model
    if not hasattr(model, 'classes_') or model.classes_ is None:
        raise ValueError("Model is not fitted")
    if not np.array_equal(model.classes_, np.array([0, 1, 2])):
        raise ValueError("Model classes_ must exactly match [0, 1, 2]")
        
    y_pred_proba = model.predict_proba(X_val)
    
    if not isinstance(y_pred_proba, np.ndarray):
        raise ValueError("predict_proba must return a numpy array")
    if y_pred_proba.ndim != 2 or y_pred_proba.shape != (len(X_val), 3):
        raise ValueError("predict_proba output shape must be (N, 3)")
    if not np.isfinite(y_pred_proba).all():
        raise ValueError("predict_proba output contains non-finite values")
    if (y_pred_proba < 0).any() or (y_pred_proba > 1).any():
        raise ValueError("predict_proba output out of [0, 1] bounds")
    if not np.allclose(y_pred_proba.sum(axis=1), 1.0, rtol=0.0, atol=1e-6):
        raise ValueError("predict_proba output rows do not sum to 1")
    
    # 0=CALL, 1=PUT, 2=NO_TRADE mapping explicitly
    c2i = {CALL: 0, PUT: 1, NO_TRADE: 2}
    y_true = y_val.map(c2i).values
    
    n_samples = len(y_true)
    
    # Pre-calculate baseline vectorized directions for speed
    p_call = y_pred_proba[:, 0]
    p_put = y_pred_proba[:, 1]
    
    directions = np.where(p_call >= p_put, 0, 1)
    dir_probs = np.where(p_call >= p_put, p_call, p_put)
    opp_probs = np.where(p_call >= p_put, p_put, p_call)
    margins = dir_probs - opp_probs
    
    candidate_results = []
    eligible_candidates = []
    
    for config in candidate_configs:
        conf_passed = dir_probs >= config.minimum_direction_probability
        margin_passed = margins >= config.minimum_probability_margin
        trade_mask = conf_passed & margin_passed
        
        decisions = np.where(trade_mask, directions, 2)
        
        trade_count = int(trade_mask.sum())
        trade_rate = float(trade_count / n_samples)
        
        call_count = int((decisions == 0).sum())
        put_count = int((decisions == 1).sum())
        no_trade_count = int((decisions == 2).sum())
        
        macro_f1 = float(f1_score(y_true, decisions, average='macro', labels=[0, 1, 2], zero_division=0))
        
        metrics = {
            "config": config,
            "validation_rows": n_samples,
            "total_predictions": n_samples,
            "CALL_count": call_count,
            "PUT_count": put_count,
            "NO_TRADE_count": no_trade_count,
            "trade_count": trade_count,
            "trade_rate": trade_rate,
            "macro_f1": macro_f1
        }
        
        candidate_results.append(metrics)
        
        if trade_rate >= min_trade_rate:
            eligible_candidates.append(metrics)
            
    if not eligible_candidates:
        raise ValueError(f"No candidate policy satisfied the minimum trade rate of {min_trade_rate}")
        
    # Deterministic Tie-Breaker:
    # 1. Highest macro_f1
    # 2. Highest trade_rate
    # 3. Highest minimum_direction_probability
    # 4. Highest minimum_probability_margin
    eligible_candidates.sort(key=lambda m: (
        m["macro_f1"],
        m["trade_rate"],
        m["config"].minimum_direction_probability,
        m["config"].minimum_probability_margin
    ), reverse=True)
    
    best = eligible_candidates[0]
    
    selection_criteria = {
        "min_trade_rate": min_trade_rate,
        "primary_metric": "macro_f1",
        "candidates_evaluated": len(candidate_configs),
        "eligible_candidates": len(eligible_candidates)
    }
    
    return PolicySelectionResult(
        selected_config=best["config"],
        validation_metrics={k: v for k, v in best.items() if k != "config"},
        candidate_results=candidate_results,
        selection_criteria=selection_criteria
    )
