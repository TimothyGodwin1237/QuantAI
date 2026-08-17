import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.metrics import accuracy_score, log_loss, precision_recall_fscore_support, confusion_matrix

from entry_ai.labeling.label_config import CALL, PUT, NO_TRADE
from entry_ai.preprocessing.training_preprocessor import PreprocessedDataset
from entry_ai.training.model_artifact import ModelArtifact
from entry_ai.evaluation.evaluation_report import EvaluationReport

def evaluate_entry_ai_model(
    model_artifact: ModelArtifact,
    preprocessed_dataset: PreprocessedDataset
) -> EvaluationReport:
    """
    Deterministically evaluates a trained ModelArtifact solely using X_validation and y_validation.
    """
    # 1. INPUT TYPE VALIDATION
    if not isinstance(model_artifact, ModelArtifact):
        raise ValueError("model_artifact must be a ModelArtifact instance")
    if model_artifact.model is None or not isinstance(model_artifact.model, xgb.XGBClassifier):
        raise ValueError("ModelArtifact must contain an XGBClassifier")
    if not model_artifact.feature_names or not isinstance(model_artifact.feature_names, list):
        raise ValueError("ModelArtifact feature_names must be a non-empty list")
    if len(model_artifact.feature_names) != len(set(model_artifact.feature_names)):
        raise ValueError("ModelArtifact feature_names must be unique")
    
    if not isinstance(preprocessed_dataset, PreprocessedDataset):
        raise ValueError("preprocessed_dataset must be a PreprocessedDataset instance")

    X_val = preprocessed_dataset.X_validation
    y_val = preprocessed_dataset.y_validation
    meta_val = preprocessed_dataset.metadata_validation

    # 2. VALIDATION DATASET GUARDS
    if len(X_val) == 0: raise ValueError("Validation dataset is empty")
    if len(X_val) != len(y_val) or len(X_val) != len(meta_val):
        raise ValueError("X_validation, y_validation, and metadata_validation length mismatch")
    if not X_val.index.equals(y_val.index) or not X_val.index.equals(meta_val.index):
        raise ValueError("Index mismatch in validation datasets")
    
    # 3. FEATURE SCHEMA VERIFICATION
    val_cols = list(X_val.columns)
    if len(val_cols) == 0: raise ValueError("Zero feature columns in validation dataset")
    if len(val_cols) != len(set(val_cols)): raise ValueError("Duplicate feature names in validation dataset")
    if val_cols != model_artifact.feature_names:
        raise ValueError("Validation feature names do not exactly match ModelArtifact feature names")
    
    for col in val_cols:
        if not pd.api.types.is_numeric_dtype(X_val[col]):
            raise ValueError(f"Non-numeric feature '{col}' in validation dataset")
    if X_val.isna().any().any(): raise ValueError("NaN features in validation dataset")
    if np.isinf(X_val).any().any(): raise ValueError("Inf features in validation dataset")

    # 4. LABEL VERIFICATION & ENCODING
    if y_val.isna().any(): raise ValueError("NaN labels in validation dataset")
    valid_labels = {CALL, PUT, NO_TRADE}
    if not set(y_val.unique()).issubset(valid_labels): raise ValueError("Invalid validation labels")
    
    expected_c2i = {CALL: 0, PUT: 1, NO_TRADE: 2}
    expected_i2c = {0: CALL, 1: PUT, 2: NO_TRADE}
    if model_artifact.class_to_index != expected_c2i: raise ValueError("Corrupted class mappings in ModelArtifact")
    if model_artifact.index_to_class != expected_i2c: raise ValueError("Corrupted class mappings in ModelArtifact")

    y_val_encoded = y_val.map(expected_c2i)
    if y_val_encoded.isna().any(): raise ValueError("Failed to encode validation labels")
    
    # 5. METADATA VERIFICATION
    if 'signal_timestamp' not in meta_val.columns: raise ValueError("signal_timestamp missing in metadata_validation")
    ts = meta_val['signal_timestamp']
    if ts.isna().any(): raise ValueError("NaN signal_timestamp in validation")
    if not pd.api.types.is_datetime64_any_dtype(ts): raise ValueError("signal_timestamp not datetime in validation")
    if ts.duplicated().any(): raise ValueError("Duplicate timestamps in validation")
    if not ts.is_monotonic_increasing: raise ValueError("Timestamps not monotonic in validation")
    
    val_start = ts.iloc[0]
    val_end = ts.iloc[-1]

    # 6. MODEL EVALUATION CONTRACT
    model = model_artifact.model
    if not hasattr(model, 'classes_') or model.classes_ is None:
        raise ValueError("Model is not fitted or missing classes_ attribute")
    if not np.array_equal(model.classes_, np.array([0, 1, 2])):
        raise ValueError("Model classes_ do not exactly match expected output order [0, 1, 2]")

    # 7. PREDICTION
    y_pred_proba = model.predict_proba(X_val)
    y_pred = model.predict(X_val)

    # 8. PROBABILITY VALIDATION
    if y_pred_proba.ndim != 2 or y_pred_proba.shape[1] != 3:
        raise ValueError("predict_proba must return exactly 3 columns")
    if len(y_pred_proba) != len(X_val):
        raise ValueError("predict_proba row count mismatch")
    if not np.isfinite(y_pred_proba).all():
        raise ValueError("Probabilities contain non-finite values")
    if (y_pred_proba < 0).any() or (y_pred_proba > 1).any():
        raise ValueError("Probabilities out of range [0, 1]")
    if not np.allclose(y_pred_proba.sum(axis=1), 1.0, atol=1e-12):
        raise ValueError("Probabilities do not sum to 1")

    # 9. METRICS CALCULATION
    y_true = y_val_encoded.values
    
    accuracy = accuracy_score(y_true, y_pred)
    loss = log_loss(y_true, y_pred_proba, labels=[0, 1, 2])
    
    macro_p, macro_r, macro_f, _ = precision_recall_fscore_support(y_true, y_pred, average='macro', labels=[0, 1, 2], zero_division=0)
    weighted_p, weighted_r, weighted_f, _ = precision_recall_fscore_support(y_true, y_pred, average='weighted', labels=[0, 1, 2], zero_division=0)
    
    class_p, class_r, class_f, class_s = precision_recall_fscore_support(y_true, y_pred, average=None, labels=[0, 1, 2], zero_division=0)
    
    def map_class(idx):
        return str(expected_i2c[idx])
        
    per_class_metrics = {
        map_class(0): {"precision": float(class_p[0]), "recall": float(class_r[0]), "f1": float(class_f[0]), "support": float(class_s[0])},
        map_class(1): {"precision": float(class_p[1]), "recall": float(class_r[1]), "f1": float(class_f[1]), "support": float(class_s[1])},
        map_class(2): {"precision": float(class_p[2]), "recall": float(class_r[2]), "f1": float(class_f[2]), "support": float(class_s[2])}
    }
    
    cm = confusion_matrix(y_true, y_pred, labels=[0, 1, 2])
    cm_list = cm.tolist()
    
    # Distributions
    true_counts = pd.Series(y_true).value_counts()
    actual_dist = {
        map_class(0): int(true_counts.get(0, 0)),
        map_class(1): int(true_counts.get(1, 0)),
        map_class(2): int(true_counts.get(2, 0))
    }
    
    pred_counts = pd.Series(y_pred).value_counts()
    predicted_dist = {
        map_class(0): int(pred_counts.get(0, 0)),
        map_class(1): int(pred_counts.get(1, 0)),
        map_class(2): int(pred_counts.get(2, 0))
    }
    
    # Probability Summary
    prob_summary = {}
    for i in range(3):
        col_probs = y_pred_proba[:, i]
        prob_summary[map_class(i)] = {
            "mean": float(np.mean(col_probs)),
            "min": float(np.min(col_probs)),
            "max": float(np.max(col_probs)),
            "count": len(col_probs)
        }

    eval_summary = {
        "model_type": model.__class__.__name__,
        "validation_rows": len(X_val),
        "feature_count": len(val_cols),
        "feature_names": val_cols,
        "class_names": model_artifact.class_names,
        "evaluation_dataset": "validation",
        "threshold_selection_performed": False,
        "training_performed": False,
        "test_data_used": False
    }

    return EvaluationReport(
        model_type=model.__class__.__name__,
        feature_names=val_cols,
        class_names=model_artifact.class_names,
        class_to_index=model_artifact.class_to_index,
        index_to_class=model_artifact.index_to_class,
        
        validation_rows=len(X_val),
        validation_start_timestamp=val_start,
        validation_end_timestamp=val_end,
        
        accuracy=float(accuracy),
        log_loss=float(loss),
        
        macro_precision=float(macro_p),
        macro_recall=float(macro_r),
        macro_f1=float(macro_f),
        
        weighted_precision=float(weighted_p),
        weighted_recall=float(weighted_r),
        weighted_f1=float(weighted_f),
        
        per_class_metrics=per_class_metrics,
        confusion_matrix=cm_list,
        predicted_class_distribution=predicted_dist,
        actual_class_distribution=actual_dist,
        probability_summary=prob_summary,
        
        validation_used_for_evaluation=True,
        training_used_for_evaluation=False,
        test_used_for_evaluation=False,
        evaluation_summary=eval_summary
    )
