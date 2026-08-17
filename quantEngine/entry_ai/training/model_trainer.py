import pandas as pd
import numpy as np
import xgboost as xgb
from typing import Dict, Any, Optional
from entry_ai.preprocessing.training_preprocessor import PreprocessedDataset
from entry_ai.labeling.label_config import CALL, PUT, NO_TRADE
from entry_ai.training.model_artifact import ModelArtifact
from sklearn.metrics import accuracy_score, log_loss

CLASS_NAMES = [CALL, PUT, NO_TRADE]
CLASS_TO_INDEX = {CALL: 0, PUT: 1, NO_TRADE: 2}
INDEX_TO_CLASS = {0: CALL, 1: PUT, 2: NO_TRADE}

def train_entry_ai_model(
    preprocessed_dataset: PreprocessedDataset,
    model_params: Optional[Dict[str, Any]] = None
) -> ModelArtifact:
    """
    Fits the baseline Entry AI XGBoost multiclass model strictly using ONLY X_train and y_train.
    Provides mathematically guaranteed structural isolation from Validation and Test data.
    """
    
    # 8. TRAINING VALIDATION
    if not isinstance(preprocessed_dataset, PreprocessedDataset):
        raise ValueError("Input must be a PreprocessedDataset")
    if model_params is not None and not isinstance(model_params, dict):
        raise ValueError("model_params must be a dictionary")
        
    # 13. INPUT IMMUTABILITY (Use safe copies of the training array)
    X_train = preprocessed_dataset.X_train.copy()
    y_train = preprocessed_dataset.y_train.copy()
    meta_train = preprocessed_dataset.metadata_train.copy()
    
    if len(X_train) == 0: raise ValueError("X_train is empty")
    if len(y_train) == 0: raise ValueError("y_train is empty")
    if len(X_train) != len(y_train): raise ValueError("X_train and y_train lengths mismatch")
    if not X_train.index.equals(y_train.index): raise ValueError("X_train and y_train indices mismatch")
    
    if len(X_train.columns) == 0: raise ValueError("Empty feature list")
    if len(X_train.columns) != len(set(X_train.columns)): raise ValueError("Duplicate feature names")
    
    for col in X_train.columns:
        if not pd.api.types.is_numeric_dtype(X_train[col]): raise ValueError("Features must be numeric")
        
    if X_train.isna().any().any(): raise ValueError("NaN features not allowed")
    if np.isinf(X_train).any().any(): raise ValueError("Inf features not allowed")
    
    valid_labels = {CALL, PUT, NO_TRADE}
    if y_train.isna().any(): raise ValueError("NaN labels not allowed")
    if not set(y_train.unique()).issubset(valid_labels): raise ValueError("Invalid labels found")
    
    # 4. REQUIRED CHANGE #2 — VALIDATE TRAINING METADATA
    if not isinstance(meta_train, pd.DataFrame): raise ValueError("metadata_train must be DataFrame")
    if len(meta_train) != len(X_train): raise ValueError("metadata_train length mismatch")
    if not meta_train.index.equals(X_train.index): raise ValueError("metadata_train index mismatch")
    if 'signal_timestamp' not in meta_train.columns: raise ValueError("signal_timestamp missing in metadata_train")
    
    ts = meta_train['signal_timestamp']
    if ts.isna().any(): raise ValueError("NaN in signal_timestamp")
    if not pd.api.types.is_datetime64_any_dtype(ts): raise ValueError("signal_timestamp must be datetime-like")
    if ts.duplicated().any(): raise ValueError("Duplicate signal_timestamp")
    if not ts.is_monotonic_increasing: raise ValueError("signal_timestamp must be monotonic")
    
    # 9. TRAINING DATA ENCODING
    encoded_y_train = y_train.map(CLASS_TO_INDEX)
    
    # 5. REQUIRED CHANGE #3 — VERIFY LABEL ENCODING
    if encoded_y_train.isna().any(): raise ValueError("Encoded labels contain NaN")
    if not pd.api.types.is_integer_dtype(encoded_y_train): raise ValueError("Encoded labels are not integers")
    
    actual_counts = encoded_y_train.value_counts()
    if 0 not in actual_counts or 1 not in actual_counts or 2 not in actual_counts:
        raise ValueError("Training requires all three classes (CALL, PUT, NO_TRADE)")
    
    # 5. MODEL PARAMETERS
    defaults = {
        'objective': 'multi:softprob',
        'num_class': 3,
        'random_state': 42,
        'n_jobs': 1,
        'n_estimators': 100,
        'max_depth': 4,
        'learning_rate': 0.1,
        'subsample': 0.8,
        'colsample_bytree': 0.8,
        'eval_metric': 'mlogloss'
    }
    
    params = defaults.copy()
    if model_params is not None:
        if 'random_state' in model_params and model_params['random_state'] != 42:
            raise ValueError("random_state must remain fixed at 42")
        if 'n_jobs' in model_params and model_params['n_jobs'] != 1:
            raise ValueError("n_jobs must remain fixed at 1 for determinism")
        if 'objective' in model_params and model_params['objective'] != 'multi:softprob':
            raise ValueError("Objective must be multi:softprob")
        if 'num_class' in model_params and model_params['num_class'] != 3:
            raise ValueError("num_class must be 3")
            
        # Strict contract for non-deterministic or unsupported baseline parameters
        if 'device' in model_params and str(model_params['device']).lower() != 'cpu':
            raise ValueError(f"device must be 'cpu' for deterministic baseline, got {model_params['device']}")
        if 'tree_method' in model_params and 'gpu' in str(model_params['tree_method']).lower():
            raise ValueError(f"tree_method cannot be GPU-based, got {model_params['tree_method']}")
        if 'booster' in model_params and str(model_params['booster']).lower() != 'gbtree':
            raise ValueError(f"booster must be 'gbtree', got {model_params['booster']}")
            
        params.update(model_params)
        
    if params['objective'] != 'multi:softprob':
        raise ValueError("Objective must be multi:softprob")
    if params['num_class'] != 3:
        raise ValueError("num_class must be 3")
    if params['random_state'] != 42:
        raise ValueError("random_state must remain fixed at 42")
    if params['n_jobs'] != 1:
        raise ValueError("n_jobs must remain fixed at 1")
        
    # 4. STRICT TRAINING ISOLATION
    model = xgb.XGBClassifier(**params)
    
    # Validation/Test arrays are NOT mapped, NOT passed to fit, NOT passed to eval_set
    model.fit(X_train, encoded_y_train)
    
    # 10. TRAINING METRICS
    preds = model.predict(X_train)
    probas = model.predict_proba(X_train)
    train_acc = float(accuracy_score(encoded_y_train, preds))
    train_ll = float(log_loss(encoded_y_train, probas))
    
    def get_stats(y_subset):
        counts = y_subset.value_counts()
        return {
            'CALL': int(counts.get(CALL, 0)),
            'PUT': int(counts.get(PUT, 0)),
            'NO_TRADE': int(counts.get(NO_TRADE, 0)),
        }
        
    train_dist = get_stats(y_train)
    if (train_dist['CALL'] != actual_counts.get(0, 0) or 
        train_dist['PUT'] != actual_counts.get(1, 0) or 
        train_dist['NO_TRADE'] != actual_counts.get(2, 0)):
        raise ValueError("Class distribution consistency check failed")
        
    # 11. TRAINING SUMMARY
    ts_train = preprocessed_dataset.metadata_train['signal_timestamp'] if not preprocessed_dataset.metadata_train.empty else pd.Series(dtype='datetime64[ns]')
    
    summary = {
        'model_type': 'XGBClassifier',
        'objective': params['objective'],
        'num_classes': params['num_class'],
        'feature_count': len(X_train.columns),
        'feature_names': list(X_train.columns),
        'training_rows': len(X_train),
        'training_start_timestamp': ts_train.iloc[0].isoformat() if len(ts_train) > 0 else None,
        'training_end_timestamp': ts_train.iloc[-1].isoformat() if len(ts_train) > 0 else None,
        'class_distribution': train_dist,
        'class_mapping': CLASS_TO_INDEX,
        'random_state': params['random_state'],
        'model_parameters': params,
        'training_accuracy': train_acc,
        'training_log_loss': train_ll,
        'validation_used_for_fit': False,
        'test_used_for_fit': False
    }
    
    if hasattr(preprocessed_dataset, 'summary'):
        summary['preprocessing'] = preprocessed_dataset.summary
        
    # 7. FEATURE ORDER PROTECTION
    return ModelArtifact(
        model=model,
        feature_names=list(X_train.columns),
        class_names=CLASS_NAMES,
        class_to_index=CLASS_TO_INDEX,
        index_to_class=INDEX_TO_CLASS,
        training_summary=summary
    )
