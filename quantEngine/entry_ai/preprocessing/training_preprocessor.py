import pandas as pd
import numpy as np
from typing import Dict, Any, Optional
from dataclasses import dataclass
from entry_ai.labeling.label_config import CALL, PUT, NO_TRADE

@dataclass(frozen=True)
class PreprocessedDataset:
    X_train: pd.DataFrame
    y_train: pd.Series
    metadata_train: pd.DataFrame

    X_validation: pd.DataFrame
    y_validation: pd.Series
    metadata_validation: pd.DataFrame

    X_test: pd.DataFrame
    y_test: pd.Series
    metadata_test: pd.DataFrame

    summary: Dict[str, Any]


def preprocess_entry_ai_dataset(
    X_train: pd.DataFrame,
    y_train: pd.Series,
    metadata_train: pd.DataFrame,
    X_validation: pd.DataFrame,
    y_validation: pd.Series,
    metadata_validation: pd.DataFrame,
    X_test: pd.DataFrame,
    y_test: pd.Series,
    metadata_test: pd.DataFrame,
    transformer: Optional[Any] = None
) -> PreprocessedDataset:
    """
    Deterministically validates, guards, and optionally transforms Entry AI datasets.
    Provides strict ML-contract enforcement ensuring no feature corruption, no target
    leakage, identical schemas, and pure structural alignment across splits.
    
    Default behavior (transformer=None) returns identity copies of the inputs,
    ideal for tree-based models like XGBoost.
    """
    
    # 3. INPUT STRUCTURAL VALIDATION, 6. NaN/Inf, 7. LABEL VALIDATION
    def validate_partition(X: pd.DataFrame, y: pd.Series, meta: pd.DataFrame, name: str):
        if not isinstance(X, pd.DataFrame): raise ValueError(f"X_{name} is not a DataFrame")
        if not isinstance(y, pd.Series): raise ValueError(f"y_{name} is not a Series")
        if not isinstance(meta, pd.DataFrame): raise ValueError(f"metadata_{name} is not a DataFrame")
        
        if len(X) == 0: raise ValueError(f"Partition {name} is empty")
        if len(X) != len(y) or len(X) != len(meta): raise ValueError(f"X, y, meta lengths mismatch in {name}")
        
        if not X.index.equals(y.index) or not X.index.equals(meta.index):
            raise ValueError(f"X, y, meta indices misaligned in {name}")
            
        if 'signal_timestamp' not in meta.columns:
            raise ValueError(f"signal_timestamp missing in metadata_{name}")
            
        ts = meta['signal_timestamp']
        if ts.isna().any(): raise ValueError(f"Null timestamps in metadata_{name}")
        if not pd.api.types.is_datetime64_any_dtype(ts): raise ValueError(f"signal_timestamp not datetime in metadata_{name}")
        if ts.duplicated().any(): raise ValueError(f"Duplicate timestamps in metadata_{name}")
        if not ts.is_monotonic_increasing: raise ValueError(f"Timestamps not monotonic in metadata_{name}")
        
        valid_labels = {CALL, PUT, NO_TRADE}
        if y.isna().any(): raise ValueError(f"NaN labels in y_{name}")
        if not set(y.unique()).issubset(valid_labels): raise ValueError(f"Invalid labels in y_{name}")
        
        # 5. NUMERIC FEATURE VALIDATION
        for col in X.columns:
            if not pd.api.types.is_numeric_dtype(X[col]):
                raise ValueError(f"Non-numeric feature '{col}' in X_{name}")
                
        if X.isna().any().any(): raise ValueError(f"NaN features in X_{name}")
        if np.isinf(X).any().any(): raise ValueError(f"Infinite features in X_{name}")
    
    validate_partition(X_train, y_train, metadata_train, "train")
    validate_partition(X_validation, y_validation, metadata_validation, "validation")
    validate_partition(X_test, y_test, metadata_test, "test")
    
    # 4. FEATURE SCHEMA VALIDATION
    train_cols = list(X_train.columns)
    if list(X_validation.columns) != train_cols:
        raise ValueError("X_validation columns do not match X_train exactly")
    if list(X_test.columns) != train_cols:
        raise ValueError("X_test columns do not match X_train exactly")
        
    # 13. INPUT IMMUTABILITY (Creates completely decoupled internal copies)
    X_train_out = X_train.copy()
    y_train_out = y_train.copy()
    meta_train_out = metadata_train.copy()
    
    X_val_out = X_validation.copy()
    y_val_out = y_validation.copy()
    meta_val_out = metadata_validation.copy()
    
    X_test_out = X_test.copy()
    y_test_out = y_test.copy()
    meta_test_out = metadata_test.copy()
    
    # 11. LEAKAGE-SAFE TRANSFORMATION ARCHITECTURE
    if transformer is not None:
        transformer.fit(X_train_out)
        
        t_train = transformer.transform(X_train_out)
        t_val = transformer.transform(X_val_out)
        t_test = transformer.transform(X_test_out)
        
        if len(t_train.shape) != 2 or len(t_val.shape) != 2 or len(t_test.shape) != 2:
            raise ValueError("Transformer output must be 2-dimensional")
        
        if t_train.shape[1] != len(train_cols) or t_val.shape[1] != len(train_cols) or t_test.shape[1] != len(train_cols):
            raise ValueError("Transformer must preserve the exact number of feature columns")
            
        # 14. OUTPUT ALIGNMENT (Preserve explicit chronological split indices)
        X_train_out = pd.DataFrame(t_train, index=X_train_out.index, columns=train_cols)
        X_val_out = pd.DataFrame(t_val, index=X_val_out.index, columns=train_cols)
        X_test_out = pd.DataFrame(t_test, index=X_test_out.index, columns=train_cols)
        
        transformed = True
        fitted_on = "X_train"
    else:
        transformed = False
        fitted_on = None
        
    def get_stats(y_subset):
        counts = y_subset.value_counts()
        return {
            'CALL': int(counts.get(CALL, 0)),
            'PUT': int(counts.get(PUT, 0)),
            'NO_TRADE': int(counts.get(NO_TRADE, 0)),
        }
        
    # 15. SUMMARY
    summary = {
        'input_train_rows': len(X_train),
        'input_validation_rows': len(X_validation),
        'input_test_rows': len(X_test),
        
        'output_train_rows': len(X_train_out),
        'output_validation_rows': len(X_val_out),
        'output_test_rows': len(X_test_out),
        
        'feature_count': len(train_cols),
        'feature_names': train_cols,
        
        'train_start_timestamp': meta_train_out['signal_timestamp'].iloc[0],
        'train_end_timestamp': meta_train_out['signal_timestamp'].iloc[-1],
        'validation_start_timestamp': meta_val_out['signal_timestamp'].iloc[0],
        'validation_end_timestamp': meta_val_out['signal_timestamp'].iloc[-1],
        'test_start_timestamp': meta_test_out['signal_timestamp'].iloc[0],
        'test_end_timestamp': meta_test_out['signal_timestamp'].iloc[-1],
        
        'train_class_distribution': get_stats(y_train_out),
        'validation_class_distribution': get_stats(y_val_out),
        'test_class_distribution': get_stats(y_test_out),
        
        'transformation_applied': transformed,
        'transformer_fitted_on': fitted_on,
        
        'invalid_train_feature_cells': 0,
        'invalid_validation_feature_cells': 0,
        'invalid_test_feature_cells': 0
    }
    
    return PreprocessedDataset(
        X_train=X_train_out,
        y_train=y_train_out,
        metadata_train=meta_train_out,
        X_validation=X_val_out,
        y_validation=y_val_out,
        metadata_validation=meta_val_out,
        X_test=X_test_out,
        y_test=y_test_out,
        metadata_test=meta_test_out,
        summary=summary
    )
