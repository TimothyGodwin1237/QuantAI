import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from entry_ai.preprocessing.training_preprocessor import preprocess_entry_ai_dataset
from entry_ai.labeling.label_config import CALL, PUT, NO_TRADE

print("Running Training Preprocessing Validation...")

n = 100
base_time = datetime(2025, 1, 1, 9, 0)
ts = [base_time + timedelta(minutes=i) for i in range(n)]

X_train = pd.DataFrame({'rsi': np.arange(70, dtype=float), 'atr': np.arange(70, dtype=float) * 2, 'ema_20': np.arange(70, dtype=float), 'ema_50': np.arange(70, dtype=float), 'volume_ratio': np.arange(70, dtype=float)})
y_train = pd.Series([CALL, PUT, NO_TRADE, CALL] * 17 + [CALL, PUT], name='label')
m_train = pd.DataFrame({'signal_timestamp': ts[:70], 'event_type': ['E']*70})
X_train.index = np.arange(70)
y_train.index = np.arange(70)
m_train.index = np.arange(70)

X_val = pd.DataFrame({'rsi': np.arange(15, dtype=float), 'atr': np.arange(15, dtype=float) * 2, 'ema_20': np.arange(15, dtype=float), 'ema_50': np.arange(15, dtype=float), 'volume_ratio': np.arange(15, dtype=float)})
y_val = pd.Series([PUT, NO_TRADE, CALL] * 5, name='label')
m_val = pd.DataFrame({'signal_timestamp': ts[70:85], 'event_type': ['E']*15})
X_val.index = np.arange(70, 85)
y_val.index = np.arange(70, 85)
m_val.index = np.arange(70, 85)

X_test = pd.DataFrame({'rsi': np.arange(15, dtype=float), 'atr': np.arange(15, dtype=float) * 2, 'ema_20': np.arange(15, dtype=float), 'ema_50': np.arange(15, dtype=float), 'volume_ratio': np.arange(15, dtype=float)})
y_test = pd.Series([NO_TRADE, CALL, PUT] * 5, name='label')
m_test = pd.DataFrame({'signal_timestamp': ts[85:100], 'event_type': ['E']*15})
X_test.index = np.arange(85, 100)
y_test.index = np.arange(85, 100)
m_test.index = np.arange(85, 100)

orig_X_train, orig_y_train, orig_m_train = X_train.copy(), y_train.copy(), m_train.copy()

# 1. Valid dataset succeeds
# 36. Default performs no transformation
prep = preprocess_entry_ai_dataset(X_train, y_train, m_train, X_val, y_val, m_val, X_test, y_test, m_test)

# 2-6, 29-38 validations:
assert len(prep.X_train) == 70
assert len(prep.X_validation) == 15
assert len(prep.X_test) == 15
assert list(prep.X_train.columns) == ["rsi", "atr", "ema_20", "ema_50", "volume_ratio"]
assert list(prep.X_validation.columns) == ["rsi", "atr", "ema_20", "ema_50", "volume_ratio"]
assert list(prep.X_test.columns) == ["rsi", "atr", "ema_20", "ema_50", "volume_ratio"]

# Immutability
pd.testing.assert_frame_equal(orig_X_train, X_train)
pd.testing.assert_series_equal(orig_y_train, y_train)

# Output alignment
assert prep.X_train.index.equals(X_train.index)
assert prep.X_validation.index.equals(X_val.index)
assert prep.X_test.index.equals(X_test.index)
assert prep.metadata_train.columns.tolist() == ['signal_timestamp', 'event_type']

assert prep.summary['transformation_applied'] is False

# Error testing wrappers
def expect_error(kwargs, msg):
    try:
        preprocess_entry_ai_dataset(**kwargs)
        assert False, f"Failed to reject: {msg}"
    except ValueError:
        pass

base_kwargs = {
    'X_train': X_train, 'y_train': y_train, 'metadata_train': m_train,
    'X_validation': X_val, 'y_validation': y_val, 'metadata_validation': m_val,
    'X_test': X_test, 'y_test': y_test, 'metadata_test': m_test
}

# 7. Non-numeric
kw = base_kwargs.copy()
kw['X_train'] = kw['X_train'].copy()
kw['X_train']['str_col'] = "test"
expect_error(kw, "non numeric feature")

# 8. NaN features
for part in ['train', 'validation', 'test']:
    kw = base_kwargs.copy()
    kw[f'X_{part}'] = kw[f'X_{part}'].copy()
    kw[f'X_{part}'].iloc[0, 0] = np.nan
    expect_error(kw, f"NaN {part} feature")
    
# 11-12. Inf features
kw = base_kwargs.copy()
kw['X_train'] = kw['X_train'].copy()
kw['X_train'].iloc[0, 0] = np.inf
expect_error(kw, "+Inf feature")
kw['X_train'].iloc[0, 0] = -np.inf
expect_error(kw, "-Inf feature")

# 13-18. Label invalid
for part in ['train', 'validation', 'test']:
    kw = base_kwargs.copy()
    kw[f'y_{part}'] = kw[f'y_{part}'].copy()
    kw[f'y_{part}'].iloc[0] = np.nan
    expect_error(kw, f"NaN {part} label")
    
    kw[f'y_{part}'] = kw[f'y_{part}'].copy()
    kw[f'y_{part}'].iloc[0] = 99
    expect_error(kw, f"invalid {part} label")

# 19-22. Timestamp invalid
kw = base_kwargs.copy()
kw['metadata_train'] = kw['metadata_train'].copy()
kw['metadata_train'].loc[1, 'signal_timestamp'] = kw['metadata_train'].loc[0, 'signal_timestamp']
expect_error(kw, "duplicate timestamp")

kw['metadata_train'] = kw['metadata_train'].copy()
kw['metadata_train'].loc[1, 'signal_timestamp'] = pd.NaT
expect_error(kw, "null timestamp")

kw['metadata_train'] = kw['metadata_train'].copy()
kw['metadata_train']['signal_timestamp'] = kw['metadata_train']['signal_timestamp'].astype(str)
expect_error(kw, "string timestamp")

# 23-24. Index mismatch
kw = base_kwargs.copy()
kw['y_train'] = kw['y_train'].copy()
kw['y_train'].index = kw['y_train'].index + 999
expect_error(kw, "y index mismatch")

# 25-28. Schema mismatch
kw = base_kwargs.copy()
kw['X_validation'] = kw['X_validation'].copy().drop(columns=['rsi'])
expect_error(kw, "validation missing column")

kw = base_kwargs.copy()
kw['X_test'] = kw['X_test'].copy()
kw['X_test'] = kw['X_test'][['atr', 'rsi', 'ema_20', 'ema_50', 'volume_ratio']]
expect_error(kw, "test reordered column")

# CRITICAL LEAKAGE TEST
class DummyScaler:
    def fit(self, X):
        self.mean_ = X.mean()
        return self
    def transform(self, X):
        # Convert to numpy to mimic a real scaler returning an array
        return (X - self.mean_).to_numpy()

kw = base_kwargs.copy()
dummy1 = DummyScaler()
prep_norm = preprocess_entry_ai_dataset(**kw, transformer=dummy1)
assert prep_norm.summary['transformation_applied'] is True

# Modify val/test with crazy values
kw_extreme = base_kwargs.copy()
kw_extreme['X_validation'] = kw_extreme['X_validation'].copy() * 1000000
kw_extreme['X_test'] = kw_extreme['X_test'].copy() * 1000000

dummy2 = DummyScaler()
prep_extreme = preprocess_entry_ai_dataset(**kw_extreme, transformer=dummy2)

# Prove training output is IDENTICAL
pd.testing.assert_frame_equal(prep_norm.X_train, prep_extreme.X_train)

# Prove training-fitted parameters remain identical despite extreme val/test inputs
pd.testing.assert_series_equal(dummy1.mean_, dummy2.mean_)

# Prove the transformation on the extreme validation set strictly used the TRAINING mean
expected_val_extreme_transformed = kw_extreme['X_validation'] - dummy1.mean_
pd.testing.assert_frame_equal(prep_extreme.X_validation, expected_val_extreme_transformed)

# Bad Transformer Test (Shape Alteration)
class BadTransformer:
    def fit(self, X): pass
    def transform(self, X): 
        # Drop a column to simulate invalid transformation
        return X.iloc[:, :-1].to_numpy()

try:
    preprocess_entry_ai_dataset(**kw, transformer=BadTransformer())
    assert False, "Failed to reject shape-altering transformer"
except ValueError:
    pass

# Bad Transformer Test (1D Alteration)
class BadTransformer1D:
    def fit(self, X): pass
    def transform(self, X): 
        return X.iloc[:, 0].to_numpy()

try:
    preprocess_entry_ai_dataset(**kw, transformer=BadTransformer1D())
    assert False, "Failed to reject 1D transformer output"
except ValueError:
    pass

print("Training Preprocessing Validation PASSED.")
