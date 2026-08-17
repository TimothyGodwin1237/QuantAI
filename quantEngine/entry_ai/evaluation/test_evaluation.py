import numpy as np
import xgboost as xgb
import pandas as pd
from sklearn.metrics import accuracy_score, f1_score, precision_score, recall_score, confusion_matrix

from entry_ai.labeling.label_config import CALL, PUT, NO_TRADE
from entry_ai.preprocessing.training_preprocessor import PreprocessedDataset
from entry_ai.training.model_artifact import ModelArtifact
from entry_ai.decision.decision_config import DecisionConfig
from entry_ai.decision.decision_policy import decide_from_probabilities
from entry_ai.evaluation.test_evaluation_result import TestEvaluationResult

def evaluate_test_set(model_artifact: ModelArtifact, dataset: PreprocessedDataset, selected_config: DecisionConfig) -> TestEvaluationResult:
    if not isinstance(model_artifact, ModelArtifact):
        raise ValueError("model_artifact must be an instance of ModelArtifact")
        
    if not isinstance(model_artifact.model, xgb.XGBClassifier):
        raise ValueError("model_artifact.model must be an XGBClassifier")
        
    if not hasattr(model_artifact.model, "classes_") or model_artifact.model.classes_ is None:
        raise ValueError("Model is not fitted")
        
    if not np.array_equal(model_artifact.model.classes_, np.array([0, 1, 2])):
        raise ValueError("Model classes_ must exactly match [0, 1, 2]")
        
    if model_artifact.class_names != [CALL, PUT, NO_TRADE]:
        raise ValueError("model_artifact.class_names must be exactly [CALL, PUT, NO_TRADE]")
    if model_artifact.class_to_index != {CALL: 0, PUT: 1, NO_TRADE: 2}:
        raise ValueError("model_artifact.class_to_index must be exact")
    if model_artifact.index_to_class != {0: CALL, 1: PUT, 2: NO_TRADE}:
        raise ValueError("model_artifact.index_to_class must be exact")
        
    if not isinstance(dataset, PreprocessedDataset):
        raise ValueError("dataset must be a PreprocessedDataset")
        
    if not isinstance(selected_config, DecisionConfig):
        raise ValueError("selected_config must be an instance of DecisionConfig")

    X_test = dataset.X_test
    y_test = dataset.y_test
    
    if len(X_test) == 0:
        raise ValueError("Test dataset is empty")
        
    if list(X_test.columns) != model_artifact.feature_names:
        raise ValueError("Test feature columns do not match ModelArtifact feature_names")
        
    if not all(pd.api.types.is_numeric_dtype(dt) for dt in X_test.dtypes):
        raise ValueError("X_test must contain only numeric features")
        
    if not np.all(np.isfinite(X_test.values)):
        raise ValueError("Test features contain NaN or Inf")
        
    if not np.all(y_test.isin([CALL, PUT, NO_TRADE])):
        raise ValueError("Test labels contain invalid classes")
        
    if not X_test.index.equals(y_test.index):
        raise ValueError("X_test and y_test indices do not align")
        
    # predict_proba exactly once
    y_pred_proba = model_artifact.model.predict_proba(X_test)
    
    if not isinstance(y_pred_proba, np.ndarray):
        raise ValueError("predict_proba must return a numpy array")
        
    if y_pred_proba.shape != (len(X_test), 3):
        raise ValueError(f"predict_proba shape {y_pred_proba.shape} is invalid, expected {(len(X_test), 3)}")
        
    if not np.isfinite(y_pred_proba).all():
        raise ValueError("predict_proba output contains non-finite values")
    if (y_pred_proba < 0).any() or (y_pred_proba > 1).any():
        raise ValueError("predict_proba output out of [0, 1] bounds")
    if not np.allclose(y_pred_proba.sum(axis=1), 1.0, rtol=0.0, atol=1e-6):
        raise ValueError("predict_proba output rows do not sum to 1")

    # Apply decision policy row-by-row
    decisions = []
    for prob in y_pred_proba:
        res = decide_from_probabilities(prob, selected_config)
        decisions.append(res.decision)
        
    decisions = np.array(decisions)
    
    # 0=CALL, 1=PUT, 2=NO_TRADE
    class_indices = [0, 1, 2]
    
    y_true_indices = y_test.map(model_artifact.class_to_index).values
    decisions_indices = np.array([model_artifact.class_to_index[d] for d in decisions])
    
    test_row_count = len(y_test)
    call_count = int(np.sum(decisions == CALL))
    put_count = int(np.sum(decisions == PUT))
    no_trade_count = int(np.sum(decisions == NO_TRADE))
    trade_count = call_count + put_count
    trade_rate = trade_count / test_row_count if test_row_count > 0 else 0.0
    
    accuracy = accuracy_score(y_true_indices, decisions_indices)
    macro_f1 = f1_score(y_true_indices, decisions_indices, average="macro", labels=class_indices, zero_division=0)
    
    precision = precision_score(y_true_indices, decisions_indices, average="macro", labels=class_indices, zero_division=0)
    recall = recall_score(y_true_indices, decisions_indices, average="macro", labels=class_indices, zero_division=0)
    
    per_class_precision = precision_score(y_true_indices, decisions_indices, average=None, labels=class_indices, zero_division=0)
    per_class_recall = recall_score(y_true_indices, decisions_indices, average=None, labels=class_indices, zero_division=0)
    
    call_precision = float(per_class_precision[0])
    put_precision = float(per_class_precision[1])
    no_trade_precision = float(per_class_precision[2])
    
    call_recall = float(per_class_recall[0])
    put_recall = float(per_class_recall[1])
    no_trade_recall = float(per_class_recall[2])
    
    cm = confusion_matrix(y_true_indices, decisions_indices, labels=class_indices)
    cm_tuple = tuple(tuple(int(v) for v in row) for row in cm)
    
    # Directional Signal Accuracy
    trade_mask = decisions != NO_TRADE
    if np.sum(trade_mask) > 0:
        directional_accuracy = float(np.mean(decisions[trade_mask] == y_test.values[trade_mask]))
    else:
        directional_accuracy = 0.0

    return TestEvaluationResult(
        selected_config=selected_config,
        test_row_count=test_row_count,
        call_count=call_count,
        put_count=put_count,
        no_trade_count=no_trade_count,
        trade_count=trade_count,
        trade_rate=trade_rate,
        accuracy=float(accuracy),
        macro_f1=float(macro_f1),
        precision=float(precision),
        recall=float(recall),
        call_precision=call_precision,
        call_recall=call_recall,
        put_precision=put_precision,
        put_recall=put_recall,
        no_trade_precision=no_trade_precision,
        no_trade_recall=no_trade_recall,
        directional_accuracy=directional_accuracy,
        confusion_matrix=cm_tuple
    )
