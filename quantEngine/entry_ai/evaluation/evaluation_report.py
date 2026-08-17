from dataclasses import dataclass
from typing import Dict, Any, List
import pandas as pd

@dataclass(frozen=True)
class EvaluationReport:
    model_type: str
    feature_names: List[str]
    class_names: List[str]
    class_to_index: Dict[str, int]
    index_to_class: Dict[int, str]
    
    validation_rows: int
    validation_start_timestamp: pd.Timestamp
    validation_end_timestamp: pd.Timestamp
    
    accuracy: float
    log_loss: float
    
    macro_precision: float
    macro_recall: float
    macro_f1: float
    
    weighted_precision: float
    weighted_recall: float
    weighted_f1: float
    
    per_class_metrics: Dict[str, Dict[str, float]]
    
    confusion_matrix: List[List[int]]
    
    predicted_class_distribution: Dict[str, int]
    actual_class_distribution: Dict[str, int]
    
    probability_summary: Dict[str, Dict[str, float | int]]
    
    validation_used_for_evaluation: bool
    training_used_for_evaluation: bool
    test_used_for_evaluation: bool
    
    evaluation_summary: Dict[str, Any]
