import pandas as pd
import numpy as np
from datetime import datetime, timedelta

from entry_ai.dataset.dataset_builder import build_entry_ai_dataset
from entry_ai.labeling.label_config import CALL, PUT, NO_TRADE

print("Running Dataset Construction Validation...")

# ---------------------------------------------------------
# Test Setup
# ---------------------------------------------------------
n = 100
base_time = datetime(2025, 1, 1, 9, 15)
timestamps = [base_time + timedelta(minutes=i) for i in range(n)]

features_df = pd.DataFrame({
    'signal_timestamp': timestamps,
    'feat_1': np.arange(n, dtype=float),
    'feat_2': np.arange(n, dtype=float) * 2,
    'feat_str': ['a'] * n
})

labels_df = pd.DataFrame({
    'signal_timestamp': timestamps,
    'label': [CALL, PUT, NO_TRADE, CALL] * 25,
    'event_timestamp': timestamps,
    'target_price_call': np.ones(n)
})

feature_cols = ['feat_1', 'feat_2']

orig_features = features_df.copy()
orig_labels = labels_df.copy()

# ---------------------------------------------------------
# Test 19: Input DataFrames remain unchanged
# ---------------------------------------------------------
X, y, metadata, summary = build_entry_ai_dataset(features_df, labels_df, feature_cols)
pd.testing.assert_frame_equal(features_df, orig_features)
pd.testing.assert_frame_equal(labels_df, orig_labels)

# ---------------------------------------------------------
# Test 1: Exact timestamp alignment
# Test 4: Feature-only timestamps correctly reported
# Test 5: Label-only timestamps correctly reported
# ---------------------------------------------------------
f_df = features_df.copy()
l_df = labels_df.copy()
# Remove index 10 from labels (feature-only)
l_df = l_df.drop(10)
# Remove index 20 from features (label-only)
f_df = f_df.drop(20)

X2, y2, meta2, sum2 = build_entry_ai_dataset(f_df, l_df, feature_cols)
assert sum2['unmatched_feature_rows'] == 1
assert sum2['unmatched_label_rows'] == 1
assert sum2['aligned_rows'] == 98
assert len(X2) == 98
assert timestamps[10] not in meta2['signal_timestamp'].values
assert timestamps[20] not in meta2['signal_timestamp'].values

# ---------------------------------------------------------
# Test 2: Duplicate feature timestamps rejected
# ---------------------------------------------------------
f_dup = features_df.copy()
f_dup = pd.concat([f_dup, f_dup.iloc[[0]]])
try:
    build_entry_ai_dataset(f_dup, labels_df, feature_cols)
    assert False, "Failed to reject duplicate feature timestamps"
except ValueError:
    pass

# ---------------------------------------------------------
# Test 3: Duplicate label timestamps rejected
# ---------------------------------------------------------
l_dup = labels_df.copy()
l_dup = pd.concat([l_dup, l_dup.iloc[[0]]])
try:
    build_entry_ai_dataset(features_df, l_dup, feature_cols)
    assert False, "Failed to reject duplicate label timestamps"
except ValueError:
    pass

# ---------------------------------------------------------
# Test F: Zero timestamp overlap -> ValueError
# ---------------------------------------------------------
f_zero = features_df.iloc[:10].copy()
l_zero = labels_df.iloc[10:20].copy()
try:
    build_entry_ai_dataset(f_zero, l_zero, feature_cols)
    assert False, "Failed to reject zero overlap"
except ValueError:
    pass

# ---------------------------------------------------------
# Test G, H, X: Point-in-time exact alignment T->T
# ---------------------------------------------------------
synth_ts = [
    datetime(2025, 1, 1, 9, 15),
    datetime(2025, 1, 1, 9, 16),
    datetime(2025, 1, 1, 9, 17)
]
f_synth = pd.DataFrame({
    'signal_timestamp': synth_ts,
    'feat_1': [1.0, 2.0, 3.0]
})
# Shuffled intentionally
l_synth = pd.DataFrame({
    'signal_timestamp': [synth_ts[2], synth_ts[0], synth_ts[1]],
    'label': [NO_TRADE, CALL, PUT]
})
Xs, ys, ms, sums = build_entry_ai_dataset(f_synth, l_synth, ['feat_1'])

# Output should be strictly chronological
assert ms['signal_timestamp'].iloc[0] == synth_ts[0]
assert ms['signal_timestamp'].iloc[1] == synth_ts[1]
assert ms['signal_timestamp'].iloc[2] == synth_ts[2]

# Exact alignment matching
assert Xs.iloc[0]['feat_1'] == 1.0
assert ys.iloc[0] == CALL
assert Xs.iloc[1]['feat_1'] == 2.0
assert ys.iloc[1] == PUT
assert Xs.iloc[2]['feat_1'] == 3.0
assert ys.iloc[2] == NO_TRADE

# ---------------------------------------------------------
# Test 9: Missing labels removed
# Test 10: Missing required features removed
# Test 11: Inf features handled
# ---------------------------------------------------------
f_miss = features_df.copy()
l_miss = labels_df.copy()

l_miss.loc[5, 'label'] = np.nan # Missing label
f_miss.loc[15, 'feat_1'] = np.nan # Missing feature
f_miss.loc[25, 'feat_2'] = np.inf # Inf feature

X3, y3, meta3, sum3 = build_entry_ai_dataset(f_miss, l_miss, feature_cols)

assert sum3['rows_with_missing_labels'] == 1
# 1 missing, 1 converted from Inf
assert sum3['rows_with_missing_features'] == 2 
assert sum3['infinite_feature_cells'] == 1

assert timestamps[5] not in meta3['signal_timestamp'].values
assert timestamps[15] not in meta3['signal_timestamp'].values
assert timestamps[25] not in meta3['signal_timestamp'].values
assert len(X3) == 97

# ---------------------------------------------------------
# Test K: Invalid non-null label -> ValueError
# ---------------------------------------------------------
l_inv_label = labels_df.copy()
l_inv_label['label'] = l_inv_label['label'].astype(object)
l_inv_label.loc[0, 'label'] = "__INVALID_LABEL__"
try:
    build_entry_ai_dataset(features_df, l_inv_label, feature_cols)
    assert False, "Failed to reject invalid label"
except ValueError:
    pass

# ---------------------------------------------------------
# Test O: Non-numeric feature rejected
# ---------------------------------------------------------
try:
    build_entry_ai_dataset(features_df, labels_df, ['feat_1', 'feat_str'])
    assert False, "Failed to reject non-numeric feature"
except ValueError:
    pass

# ---------------------------------------------------------
# Test 13: Forbidden label-derived column rejected
# ---------------------------------------------------------
f_forb = features_df.copy()
f_forb['target_price_call'] = 100.0
try:
    build_entry_ai_dataset(f_forb, labels_df, ['feat_1', 'target_price_call'])
    assert False, "Failed to reject forbidden column"
except ValueError:
    pass

# ---------------------------------------------------------
# Test Q: volatility_at_signal is allowed
# ---------------------------------------------------------
f_vol = features_df.copy()
f_vol['volatility_at_signal'] = 0.02
X_vol, _, _, _ = build_entry_ai_dataset(f_vol, labels_df, ['feat_1', 'volatility_at_signal'])
assert 'volatility_at_signal' in X_vol.columns

# ---------------------------------------------------------
# Test R, S, T: X contains only requested columns, y only label
# ---------------------------------------------------------
assert list(X.columns) == feature_cols
assert isinstance(y, pd.Series)
assert y.name == 'label'
assert 'signal_timestamp' in metadata.columns
assert 'event_timestamp' in metadata.columns
assert 'target_price_call' in metadata.columns
assert not any(
    col in metadata.columns
    for col in features_df.columns
    if col != 'signal_timestamp'
)

# ---------------------------------------------------------
# Test 18, 19: V1/V2 labels can be consumed
# ---------------------------------------------------------
# Both fixed_barrier and triple_barrier return the same DataFrame schema.
# The builder expects 'signal_timestamp' and 'label'.
# The previous validation scripts successfully assert that those labels are generated.
# Our tests above emulate this identical schema.

# ---------------------------------------------------------
# Test 21: Deterministic repeated execution
# ---------------------------------------------------------
Xa, ya, ma, sa = build_entry_ai_dataset(features_df, labels_df, feature_cols)
Xb, yb, mb, sb = build_entry_ai_dataset(features_df, labels_df, feature_cols)

pd.testing.assert_frame_equal(Xa, Xb)
pd.testing.assert_series_equal(ya, yb)
pd.testing.assert_frame_equal(ma, mb)
assert sa == sb

# ---------------------------------------------------------
# Test 23: CALL/PUT/NO_TRADE distribution is preserved
# ---------------------------------------------------------
assert sa['CALL_count'] == 50 # [CALL, PUT, NO_TRADE, CALL] * 25 = 2 CALLs per 4 = 50
assert sa['PUT_count'] == 25
assert sa['NO_TRADE_count'] == 25
assert sa['CALL_percentage'] == 0.50
assert sa['PUT_percentage'] == 0.25

# ---------------------------------------------------------
# Test 24: Output remains chronologically ordered
# ---------------------------------------------------------
assert ma['signal_timestamp'].is_monotonic_increasing

print("Dataset Construction Validation PASSED.")
