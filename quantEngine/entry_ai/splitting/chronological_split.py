import pandas as pd
import numpy as np
from typing import Dict, Any
from dataclasses import dataclass
from entry_ai.labeling.label_config import CALL, PUT, NO_TRADE

@dataclass
class SplitDataset:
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

def split_entry_ai_dataset(
    X: pd.DataFrame,
    y: pd.Series,
    metadata: pd.DataFrame,
    train_ratio: float = 0.70,
    validation_ratio: float = 0.15,
    test_ratio: float = 0.15,
    purge_candles: int = 0
) -> SplitDataset:
    """
    Deterministically splits an Entry AI dataset into strictly chronological 
    train, validation, and test partitions, aligning X, y, and metadata.
    
    Purges `purge_candles` from the boundaries between partitions to prevent 
    forward-looking label leakage.
    
    Args:
        X: Feature DataFrame.
        y: Target label Series.
        metadata: DataFrame containing signal_timestamp.
        train_ratio: Proportion of rows for training.
        validation_ratio: Proportion of rows for validation.
        test_ratio: Proportion of rows for testing.
        purge_candles: Number of rows to drop on BOTH sides of dataset boundaries.
            This must be >= the maximum future label horizon to ensure complete 
            label-window isolation. For example, if lookahead_candles=15, 
            purge_candles should typically be 15.
        
    Returns:
        A SplitDataset dataclass containing the partitioned DataFrames and an extensive summary.
    """
    # 1. INPUT VALIDATION
    if not isinstance(X, pd.DataFrame):
        raise ValueError("X must be a pandas DataFrame")
    if not isinstance(y, pd.Series):
        raise ValueError("y must be a pandas Series")
    if not isinstance(metadata, pd.DataFrame):
        raise ValueError("metadata must be a pandas DataFrame")
        
    n_rows = len(X)
    if n_rows == 0:
        raise ValueError("Dataset is empty")
    if len(y) != n_rows or len(metadata) != n_rows:
        raise ValueError("X, y, and metadata must have the same length")
        
    if not X.index.equals(y.index) or not X.index.equals(metadata.index):
        raise ValueError("X, y, and metadata indices must be exactly aligned")
        
    if y.isna().any():
        raise ValueError("y contains NaN labels")
        
    valid_labels = {CALL, PUT, NO_TRADE}
    if not set(y.unique()).issubset(valid_labels):
        raise ValueError("y contains invalid labels")
        
    if 'signal_timestamp' not in metadata.columns:
        raise ValueError("metadata must contain 'signal_timestamp'")
        
    if metadata['signal_timestamp'].isna().any():
        raise ValueError("metadata signal_timestamp contains null/NaT values")
        
    if not pd.api.types.is_datetime64_any_dtype(metadata['signal_timestamp']):
        raise ValueError("metadata signal_timestamp must be a datetime-like type")
        
    if metadata['signal_timestamp'].duplicated().any():
        raise ValueError("Duplicate signal_timestamp found")
        
    if not metadata['signal_timestamp'].is_monotonic_increasing:
        raise ValueError("Dataset is not chronologically ordered")
        
    if train_ratio <= 0 or validation_ratio <= 0 or test_ratio <= 0:
        raise ValueError("Ratios must be > 0")
        
    if not np.isclose(train_ratio + validation_ratio + test_ratio, 1.0, atol=1e-6):
        raise ValueError("Ratios must sum to 1.0")
        
    if (
        isinstance(purge_candles, bool) 
        or not isinstance(purge_candles, int) 
        or purge_candles < 0
    ):
        raise ValueError("purge_candles must be a non-negative integer")
        
    # 2. EXACT ROW ALIGNMENT & 7. DATASET IMMUTABILITY
    # Create internal copies and reset index to ensure clean integer slicing
    X_internal = X.copy().reset_index(drop=True)
    y_internal = y.copy().reset_index(drop=True)
    meta_internal = metadata.copy().reset_index(drop=True)
    
    # 4. BASIC CHRONOLOGICAL SPLIT
    train_end = int(np.floor(n_rows * train_ratio))
    validation_end = train_end + int(np.floor(n_rows * validation_ratio))
    
    if train_end <= 0 or validation_end <= train_end or validation_end >= n_rows:
        raise ValueError("Dataset too small to yield requested partitions")
        
    # 5. PURGE / LEAKAGE PROTECTION
    train_idx_end = train_end - purge_candles
    val_idx_start = train_end + purge_candles
    val_idx_end = validation_end - purge_candles
    test_idx_start = validation_end + purge_candles
    
    if train_idx_end <= 0:
        raise ValueError("purge_candles removes entire train partition")
    if val_idx_start >= val_idx_end:
        raise ValueError("purge_candles removes entire validation partition")
    if test_idx_start >= n_rows:
        raise ValueError("purge_candles removes entire test partition")
        
    # CREATE SLICES
    # 6. WHY PURGE EXISTS
    # Features at time T are allowed to use information available at T.
    # Labels at T are allowed to use future candles after T.
    # Therefore, samples close to a train/validation/test boundary may have overlapping future-label windows.
    # Purging prevents these boundary samples from contaminating adjacent datasets.
    
    train_mask = slice(0, train_idx_end)
    val_mask = slice(val_idx_start, val_idx_end)
    test_mask = slice(test_idx_start, n_rows)
    
    X_train = X_internal.iloc[train_mask]
    y_train = y_internal.iloc[train_mask]
    meta_train = meta_internal.iloc[train_mask]
    
    X_val = X_internal.iloc[val_mask]
    y_val = y_internal.iloc[val_mask]
    meta_val = meta_internal.iloc[val_mask]
    
    X_test = X_internal.iloc[test_mask]
    y_test = y_internal.iloc[test_mask]
    meta_test = meta_internal.iloc[test_mask]
    
    # 10. TIMESTAMP BOUNDARY VALIDATION
    if meta_train['signal_timestamp'].iloc[-1] >= meta_val['signal_timestamp'].iloc[0]:
        raise ValueError("Validation partition starts before or on Train end")
    if meta_val['signal_timestamp'].iloc[-1] >= meta_test['signal_timestamp'].iloc[0]:
        raise ValueError("Test partition starts before or on Validation end")
    
    # 8. CLASS DISTRIBUTION
    def get_stats(y_subset):
        counts = y_subset.value_counts()
        total = len(y_subset)
        return {
            'CALL_count': int(counts.get(CALL, 0)),
            'PUT_count': int(counts.get(PUT, 0)),
            'NO_TRADE_count': int(counts.get(NO_TRADE, 0)),
            'CALL_percentage': float(counts.get(CALL, 0) / total) if total > 0 else 0.0,
            'PUT_percentage': float(counts.get(PUT, 0) / total) if total > 0 else 0.0,
            'NO_TRADE_percentage': float(counts.get(NO_TRADE, 0) / total) if total > 0 else 0.0,
        }
        
    train_stats = get_stats(y_train)
    val_stats = get_stats(y_val)
    test_stats = get_stats(y_test)
    
    total_purged = (val_idx_start - train_idx_end) + (test_idx_start - val_idx_end)
    
    # 9. SUMMARY
    summary = {
        'input_rows': n_rows,
        'train_rows_before_purge': train_end,
        'validation_rows_before_purge': validation_end - train_end,
        'test_rows_before_purge': n_rows - validation_end,
        
        'train_rows': len(X_train),
        'validation_rows': len(X_val),
        'test_rows': len(X_test),
        
        'train_boundary_purged_rows': purge_candles,
        'validation_boundary_purged_rows': purge_candles * 2,
        'test_boundary_purged_rows': purge_candles,
        
        'train_start_timestamp': meta_train['signal_timestamp'].iloc[0],
        'train_end_timestamp': meta_train['signal_timestamp'].iloc[-1],
        'validation_start_timestamp': meta_val['signal_timestamp'].iloc[0],
        'validation_end_timestamp': meta_val['signal_timestamp'].iloc[-1],
        'test_start_timestamp': meta_test['signal_timestamp'].iloc[0],
        'test_end_timestamp': meta_test['signal_timestamp'].iloc[-1],
        
        'train_class_distribution': {
            'CALL': train_stats['CALL_count'],
            'PUT': train_stats['PUT_count'],
            'NO_TRADE': train_stats['NO_TRADE_count']
        },
        'validation_class_distribution': {
            'CALL': val_stats['CALL_count'],
            'PUT': val_stats['PUT_count'],
            'NO_TRADE': val_stats['NO_TRADE_count']
        },
        'test_class_distribution': {
            'CALL': test_stats['CALL_count'],
            'PUT': test_stats['PUT_count'],
            'NO_TRADE': test_stats['NO_TRADE_count']
        },
        
        'train_class_percentages': {
            'CALL': train_stats['CALL_percentage'],
            'PUT': train_stats['PUT_percentage'],
            'NO_TRADE': train_stats['NO_TRADE_percentage']
        },
        'validation_class_percentages': {
            'CALL': val_stats['CALL_percentage'],
            'PUT': val_stats['PUT_percentage'],
            'NO_TRADE': val_stats['NO_TRADE_percentage']
        },
        'test_class_percentages': {
            'CALL': test_stats['CALL_percentage'],
            'PUT': test_stats['PUT_percentage'],
            'NO_TRADE': test_stats['NO_TRADE_percentage']
        },
        
        'train_ratio': train_ratio,
        'validation_ratio': validation_ratio,
        'test_ratio': test_ratio,
        'purge_candles': purge_candles,
        'total_purged_rows': total_purged
    }
    
    return SplitDataset(
        X_train=X_train,
        y_train=y_train,
        metadata_train=meta_train,
        X_validation=X_val,
        y_validation=y_val,
        metadata_validation=meta_val,
        X_test=X_test,
        y_test=y_test,
        metadata_test=meta_test,
        summary=summary
    )
