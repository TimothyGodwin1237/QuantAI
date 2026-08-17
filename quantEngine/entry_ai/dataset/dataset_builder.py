import pandas as pd
import numpy as np
from typing import Tuple, List, Dict, Any
from entry_ai.labeling.label_config import CALL, PUT, NO_TRADE

FORBIDDEN_COLUMNS = {
    'label', 'label_name', 'event_timestamp', 'event_price',
    'event_offset', 'event_type', 'call_outcome', 'put_outcome',
    'evaluation_window_end_timestamp', 'evaluation_window_end_price',
    'evaluation_end_timestamp', 'evaluation_end_price',
    'target_price_call', 'stop_price_call', 'target_price_put',
    'stop_price_put', 'entry_timestamp', 'entry_price',
    'signal_timestamp'
}

def build_entry_ai_dataset(
    features_df: pd.DataFrame, 
    labels_df: pd.DataFrame, 
    feature_cols: List[str]
) -> Tuple[pd.DataFrame, pd.Series, pd.DataFrame, Dict[str, Any]]:
    """
    Constructs a deterministic, leakage-safe dataset strictly aligned on signal_timestamp.
    
    Args:
        features_df: DataFrame containing computed point-in-time features.
        labels_df: DataFrame containing V1 or V2 label outputs.
        feature_cols: Explicit list of valid model input features.
        
    Returns:
        X: DataFrame of feature variables (numeric only, chronological).
        y: Series of target labels.
        metadata: DataFrame containing timestamps and label metadata.
        summary: Dictionary with precise alignment and data-quality statistics.
    """
    # 1. Validation
    if not isinstance(features_df, pd.DataFrame) or not isinstance(labels_df, pd.DataFrame):
        raise ValueError("features_df and labels_df must be pandas DataFrames")
    
    if not feature_cols or not isinstance(feature_cols, list):
        raise ValueError("feature_cols must be an explicit, non-empty list")
        
    if 'signal_timestamp' not in features_df.columns:
        raise ValueError("features_df must contain 'signal_timestamp' column")
    if 'signal_timestamp' not in labels_df.columns:
        raise ValueError("labels_df must contain 'signal_timestamp' column")
        
    if features_df['signal_timestamp'].duplicated().any():
        raise ValueError("Duplicate signal_timestamp in features_df")
    if labels_df['signal_timestamp'].duplicated().any():
        raise ValueError("Duplicate signal_timestamp in labels_df")
        
    for col in feature_cols:
        if col not in features_df.columns:
            raise ValueError(f"Requested feature column '{col}' missing from features_df")
        if col in FORBIDDEN_COLUMNS:
            raise ValueError(f"Forbidden label-derived future column requested in feature_cols: {col}")
            
    if 'label' not in labels_df.columns:
        raise ValueError("labels_df missing 'label' column")
        
    # 2. Immutability
    features = features_df.copy()
    labels = labels_df.copy()
    
    # 3. Track Initial Stats
    stats = {
        'input_feature_rows': len(features),
        'input_label_rows': len(labels),
        'feature_columns': feature_cols,
        'output_feature_count': len(feature_cols),
    }
    
    # 4. Strict Inner Alignment
    feat_ts = set(features['signal_timestamp'])
    lbl_ts = set(labels['signal_timestamp'])
    
    stats['unmatched_feature_rows'] = len(feat_ts - lbl_ts)
    stats['unmatched_label_rows'] = len(lbl_ts - feat_ts)
    stats['feature_only_rows'] = len(feat_ts - lbl_ts)
    stats['label_only_rows'] = len(lbl_ts - feat_ts)
    stats['duplicate_feature_timestamps'] = 0
    stats['duplicate_label_timestamps'] = 0
    
    # Exact inner join prevents any positional mismatch
    aligned_df = pd.merge(features, labels, on='signal_timestamp', how='inner', suffixes=('_feat', '_lbl'))
    stats['aligned_rows'] = len(aligned_df)
    
    if len(aligned_df) == 0:
        raise ValueError("Zero overlapping signal_timestamps between features and labels")

    # 5. Numeric Validation
    for col in feature_cols:
        if not pd.api.types.is_numeric_dtype(aligned_df[col]):
            raise ValueError(f"Feature column '{col}' is non-numeric. Only numeric ML features are supported.")
            
    # 6. Infinity Handling
    feature_matrix = aligned_df[feature_cols].to_numpy(dtype=float)
    inf_mask = np.isinf(feature_matrix)
    inf_count = int(np.sum(inf_mask))
    rows_affected = int(np.sum(np.any(inf_mask, axis=1)))
    
    stats['infinite_feature_cells'] = inf_count
    stats['rows_affected_by_infinity'] = rows_affected
    stats['inf_feature_values'] = inf_count
    
    if inf_count > 0:
        aligned_df[feature_cols] = aligned_df[feature_cols].replace([np.inf, -np.inf], np.nan)
        
    # 7. Missing/Invalid Label Handling
    valid_labels = {CALL, PUT, NO_TRADE}
    non_null_labels = aligned_df['label'].dropna()
    invalid_mask = ~non_null_labels.isin(valid_labels)
    if invalid_mask.any():
        raise ValueError(f"Invalid label values found: {non_null_labels[invalid_mask].unique()}")
        
    missing_label_mask = aligned_df['label'].isna()
    stats['rows_with_missing_labels'] = int(missing_label_mask.sum())
    stats['missing_label_rows'] = stats['rows_with_missing_labels']
    stats['rows_with_invalid_labels'] = 0
    
    aligned_df = aligned_df[~missing_label_mask]
    
    # 8. Missing Feature Handling
    missing_feature_mask = aligned_df[feature_cols].isna().any(axis=1)
    stats['rows_with_missing_features'] = int(missing_feature_mask.sum())
    stats['missing_feature_rows'] = stats['rows_with_missing_features']
    
    aligned_df = aligned_df[~missing_feature_mask]
    
    # 9. Chronological Enforcement
    aligned_df = aligned_df.sort_values('signal_timestamp').reset_index(drop=True)
    
    # 10. Output Structuring
    X = aligned_df[feature_cols].copy()
    y = aligned_df['label'].copy()
    
    # Metadata includes signal_timestamp and label-side metadata only
    # Discard unselected feature columns
    label_meta_cols = [c for c in labels.columns if c != 'label']
    meta_cols_in_aligned = []
    for c in label_meta_cols:
        if c in aligned_df.columns:
            meta_cols_in_aligned.append(c)
        elif f"{c}_lbl" in aligned_df.columns:
            meta_cols_in_aligned.append(f"{c}_lbl")
            
    metadata = aligned_df[meta_cols_in_aligned].copy()
    # Rename any suffixed label columns back to their original names
    metadata.rename(columns=lambda x: x[:-4] if x.endswith('_lbl') else x, inplace=True)
    
    # Finalize Stats
    output_rows = len(X)
    stats['output_rows'] = output_rows
    stats['final_rows'] = output_rows
    stats['removed_rows'] = stats['aligned_rows'] - output_rows
    
    counts = y.value_counts()
    stats['CALL_count'] = int(counts.get(CALL, 0))
    stats['PUT_count'] = int(counts.get(PUT, 0))
    stats['NO_TRADE_count'] = int(counts.get(NO_TRADE, 0))
    
    if output_rows > 0:
        stats['CALL_percentage'] = float(stats['CALL_count'] / output_rows)
        stats['PUT_percentage'] = float(stats['PUT_count'] / output_rows)
        stats['NO_TRADE_percentage'] = float(stats['NO_TRADE_count'] / output_rows)
        stats['first_timestamp'] = aligned_df['signal_timestamp'].iloc[0]
        stats['last_timestamp'] = aligned_df['signal_timestamp'].iloc[-1]
    else:
        stats['CALL_percentage'] = 0.0
        stats['PUT_percentage'] = 0.0
        stats['NO_TRADE_percentage'] = 0.0
        stats['first_timestamp'] = None
        stats['last_timestamp'] = None
        
    stats['output_class_distribution'] = {
        'CALL': stats['CALL_count'],
        'PUT': stats['PUT_count'],
        'NO_TRADE': stats['NO_TRADE_count']
    }
        
    return X, y, metadata, stats
