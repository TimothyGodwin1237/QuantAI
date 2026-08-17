import pandas as pd
import numpy as np
from datetime import datetime, timedelta

from entry_ai.splitting import split_entry_ai_dataset
from entry_ai.labeling.label_config import CALL, PUT, NO_TRADE

print("Running Chronological Split Validation...")

# ---------------------------------------------------------
# Test Setup
# ---------------------------------------------------------
n = 100
base_time = datetime(2025, 1, 1, 9, 0)
timestamps = [base_time + timedelta(minutes=i) for i in range(n)]

X = pd.DataFrame({
    'feat_1': np.arange(n),
    'feat_2': np.arange(n) * 2
})

y = pd.Series([CALL, PUT, NO_TRADE, CALL] * 25, name='label')

metadata = pd.DataFrame({
    'signal_timestamp': timestamps,
    'event_timestamp': timestamps
})

orig_X = X.copy()
orig_y = y.copy()
orig_metadata = metadata.copy()

# ---------------------------------------------------------
# Test 1-8: Basic Split & Chronology
# ---------------------------------------------------------
split_data = split_entry_ai_dataset(X, y, metadata, 0.70, 0.15, 0.15, purge_candles=0)

assert len(split_data.X_train) == 70
assert len(split_data.X_validation) == 15
assert len(split_data.X_test) == 15
assert len(split_data.y_train) == 70
assert len(split_data.y_validation) == 15
assert len(split_data.y_test) == 15
assert len(split_data.metadata_train) == 70
assert len(split_data.metadata_validation) == 15
assert len(split_data.metadata_test) == 15

# Verify chronology
assert split_data.metadata_train['signal_timestamp'].is_monotonic_increasing
assert split_data.metadata_validation['signal_timestamp'].is_monotonic_increasing
assert split_data.metadata_test['signal_timestamp'].is_monotonic_increasing

# Verify boundary ordering (no overlap)
assert split_data.metadata_train['signal_timestamp'].iloc[-1] < split_data.metadata_validation['signal_timestamp'].iloc[0]
assert split_data.metadata_validation['signal_timestamp'].iloc[-1] < split_data.metadata_test['signal_timestamp'].iloc[0]

# Verify exact timestamps (no shuffling)
assert split_data.metadata_train['signal_timestamp'].iloc[-1] == timestamps[69]
assert split_data.metadata_validation['signal_timestamp'].iloc[0] == timestamps[70]
assert split_data.metadata_validation['signal_timestamp'].iloc[-1] == timestamps[84]
assert split_data.metadata_test['signal_timestamp'].iloc[0] == timestamps[85]

# ---------------------------------------------------------
# Test 23-25: Inputs remain unchanged
# ---------------------------------------------------------
pd.testing.assert_frame_equal(X, orig_X)
pd.testing.assert_series_equal(y, orig_y)
pd.testing.assert_frame_equal(metadata, orig_metadata)

# ---------------------------------------------------------
# Test 26: Determinism
# ---------------------------------------------------------
split2 = split_entry_ai_dataset(X, y, metadata, 0.7, 0.15, 0.15, purge_candles=0)
pd.testing.assert_frame_equal(split_data.X_train, split2.X_train)
pd.testing.assert_frame_equal(split_data.X_validation, split2.X_validation)
pd.testing.assert_frame_equal(split_data.X_test, split2.X_test)

# ---------------------------------------------------------
# Test 18, 19, 20, 21, 30: Purge Implementation
# ---------------------------------------------------------
split_purged = split_entry_ai_dataset(X, y, metadata, 0.70, 0.15, 0.15, purge_candles=3)

# Train dropped last 3 (idx 67, 68, 69)
assert len(split_purged.X_train) == 67
# Val dropped first 3 (idx 70, 71, 72) and last 3 (idx 82, 83, 84)
assert len(split_purged.X_validation) == 9
# Test dropped first 3 (idx 85, 86, 87)
assert len(split_purged.X_test) == 12

# Explicit timestamp boundary check to prove the exact rows dropped
assert split_purged.metadata_train['signal_timestamp'].iloc[-1] == timestamps[66]
assert split_purged.metadata_validation['signal_timestamp'].iloc[0] == timestamps[73]
assert split_purged.metadata_validation['signal_timestamp'].iloc[-1] == timestamps[81]
assert split_purged.metadata_test['signal_timestamp'].iloc[0] == timestamps[88]

# ---------------------------------------------------------
# Explicit Output Alignment Test
# ---------------------------------------------------------
assert split_purged.X_train.index.equals(split_purged.y_train.index)
assert split_purged.X_train.index.equals(split_purged.metadata_train.index)

assert split_purged.X_validation.index.equals(split_purged.y_validation.index)
assert split_purged.X_validation.index.equals(split_purged.metadata_validation.index)

assert split_purged.X_test.index.equals(split_purged.y_test.index)
assert split_purged.X_test.index.equals(split_purged.metadata_test.index)

# ---------------------------------------------------------
# Test 27, 28: Summary matching
# ---------------------------------------------------------
s = split_purged.summary
assert s['train_rows'] == 67
assert s['validation_rows'] == 9
assert s['test_rows'] == 12
assert s['train_boundary_purged_rows'] == 3
assert s['validation_boundary_purged_rows'] == 6
assert s['test_boundary_purged_rows'] == 3
assert s['total_purged_rows'] == 12
assert s['train_start_timestamp'] == split_purged.metadata_train['signal_timestamp'].iloc[0]
assert s['test_end_timestamp'] == split_purged.metadata_test['signal_timestamp'].iloc[-1]

# ---------------------------------------------------------
# Test 9: Duplicate timestamps
# ---------------------------------------------------------
m_dup = metadata.copy()
m_dup.loc[0, 'signal_timestamp'] = timestamps[1]
try:
    split_entry_ai_dataset(X, y, m_dup)
    assert False, "Failed to reject duplicate timestamp"
except ValueError:
    pass

# ---------------------------------------------------------
# Test 10: Missing signal_timestamp
# ---------------------------------------------------------
m_mis = metadata.copy().drop(columns=['signal_timestamp'])
try:
    split_entry_ai_dataset(X, y, m_mis)
    assert False, "Failed to reject missing signal_timestamp"
except ValueError:
    pass

# ---------------------------------------------------------
# Test 11: Invalid ratios
# ---------------------------------------------------------
try:
    split_entry_ai_dataset(X, y, metadata, -0.1, 0.5, 0.6)
    assert False, "Failed to reject negative ratios"
except ValueError:
    pass

# ---------------------------------------------------------
# Test 12: Ratios do not sum to 1
# ---------------------------------------------------------
try:
    split_entry_ai_dataset(X, y, metadata, 0.7, 0.2, 0.2)
    assert False, "Failed to reject non-1 sum ratios"
except ValueError:
    pass

# ---------------------------------------------------------
# Test 13: Empty dataset
# ---------------------------------------------------------
try:
    split_entry_ai_dataset(X.iloc[0:0], y.iloc[0:0], metadata.iloc[0:0])
    assert False, "Failed to reject empty dataset"
except ValueError:
    pass

# ---------------------------------------------------------
# Test 14: Invalid labels
# ---------------------------------------------------------
y_inv = y.copy().astype(object)
y_inv.iloc[0] = "__INVALID__"
try:
    split_entry_ai_dataset(X, y_inv, metadata)
    assert False, "Failed to reject invalid labels"
except ValueError:
    pass

# ---------------------------------------------------------
# Test 15: NaN labels
# ---------------------------------------------------------
y_nan = y.copy().astype(float)
y_nan.iloc[0] = np.nan
try:
    split_entry_ai_dataset(X, y_nan, metadata)
    assert False, "Failed to reject NaN labels"
except ValueError:
    pass

# ---------------------------------------------------------
# Test 16, 17: Negative / non-integer / bool purge
# ---------------------------------------------------------
try:
    split_entry_ai_dataset(X, y, metadata, purge_candles=-1)
    assert False, "Failed to reject negative purge"
except ValueError:
    pass
try:
    split_entry_ai_dataset(X, y, metadata, purge_candles=1.5)
    assert False, "Failed to reject float purge"
except ValueError:
    pass
try:
    split_entry_ai_dataset(X, y, metadata, purge_candles=True)
    assert False, "Failed to reject bool purge"
except ValueError:
    pass

# ---------------------------------------------------------
# Test 29: Small dataset failure / Impossible purge=15
# ---------------------------------------------------------
try:
    # 100 rows, val gets 15, purge 15 on both ends => val length 15 - 30 = -15 < 0
    split_entry_ai_dataset(
        X,
        y,
        metadata,
        0.70,
        0.15,
        0.15,
        purge_candles=15
    )
    assert False, "Failed to reject dataset where purge eliminates validation partition"
except ValueError:
    pass

# ---------------------------------------------------------
# Test A, B, C: Exact Index Alignment Validations
# ---------------------------------------------------------
y_misaligned = y.copy()
y_misaligned.index = y_misaligned.index + 1000
try:
    split_entry_ai_dataset(X, y_misaligned, metadata)
    assert False, "Failed to reject y with misaligned index"
except ValueError:
    pass

meta_misaligned = metadata.copy()
meta_misaligned.index = meta_misaligned.index + 1000
try:
    split_entry_ai_dataset(X, y, meta_misaligned)
    assert False, "Failed to reject metadata with misaligned index"
except ValueError:
    pass

X_shuffled = X.copy()
X_shuffled.index = X_shuffled.index[::-1]
try:
    split_entry_ai_dataset(X_shuffled, y, metadata)
    assert False, "Failed to reject misordered index"
except ValueError:
    pass

# ---------------------------------------------------------
# Test: Null Timestamp
# ---------------------------------------------------------
m_null_ts = metadata.copy()
m_null_ts.loc[10, 'signal_timestamp'] = pd.NaT
try:
    split_entry_ai_dataset(X, y, m_null_ts)
    assert False, "Failed to reject null timestamp"
except ValueError:
    pass

# ---------------------------------------------------------
# Test: Invalid Timestamp Type
# ---------------------------------------------------------
m_inv_type = metadata.copy()
m_inv_type['signal_timestamp'] = m_inv_type['signal_timestamp'].astype(str)
try:
    split_entry_ai_dataset(X, y, m_inv_type)
    assert False, "Failed to reject string timestamp"
except ValueError:
    pass

# ---------------------------------------------------------
# Test: Realistic Larger-Dataset Purge (n=1000, purge=15)
# ---------------------------------------------------------
n_large = 1000
timestamps_large = [base_time + timedelta(minutes=i) for i in range(n_large)]

X_large = pd.DataFrame({
    'feat_1': np.arange(n_large),
    'feat_2': np.arange(n_large) * 2
})
y_large = pd.Series([CALL, PUT, NO_TRADE, CALL] * (n_large // 4), name='label')
metadata_large = pd.DataFrame({
    'signal_timestamp': timestamps_large
})

split_large = split_entry_ai_dataset(
    X_large,
    y_large,
    metadata_large,
    train_ratio=0.70,
    validation_ratio=0.15,
    test_ratio=0.15,
    purge_candles=15
)

# Verify expected partitions lengths
assert len(split_large.X_train) == 685
assert len(split_large.X_validation) == 120
assert len(split_large.X_test) == 135

s_large = split_large.summary
assert s_large['train_rows'] == 685
assert s_large['validation_rows'] == 120
assert s_large['test_rows'] == 135
assert s_large['total_purged_rows'] == 60

# Verify expected timestamps to ensure exact boundaries dropped
assert split_large.metadata_train['signal_timestamp'].iloc[-1] == timestamps_large[684]
assert split_large.metadata_validation['signal_timestamp'].iloc[0] == timestamps_large[715]
assert split_large.metadata_validation['signal_timestamp'].iloc[-1] == timestamps_large[834]
assert split_large.metadata_test['signal_timestamp'].iloc[0] == timestamps_large[865]

# Verify strict chronological progression and no overlap
assert split_large.metadata_train['signal_timestamp'].iloc[-1] < split_large.metadata_validation['signal_timestamp'].iloc[0]
assert split_large.metadata_validation['signal_timestamp'].iloc[-1] < split_large.metadata_test['signal_timestamp'].iloc[0]

# Verify exact index alignment
assert split_large.X_train.index.equals(split_large.y_train.index)
assert split_large.X_train.index.equals(split_large.metadata_train.index)
assert split_large.X_validation.index.equals(split_large.y_validation.index)
assert split_large.X_validation.index.equals(split_large.metadata_validation.index)
assert split_large.X_test.index.equals(split_large.y_test.index)
assert split_large.X_test.index.equals(split_large.metadata_test.index)

print("Chronological Split Validation PASSED.")
