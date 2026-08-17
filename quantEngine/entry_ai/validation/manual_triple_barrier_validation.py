import pandas as pd
import numpy as np
from datetime import datetime, timedelta

from entry_ai.labeling.triple_barrier import generate_triple_barrier_labels
from entry_ai.labeling.label_config import CALL, PUT, NO_TRADE

print("Running V2 Triple-Barrier Label Final Hardening Validation...")

# Create synthetic data
n = 200
base_time = datetime(2025, 1, 1, 9, 15)
timestamps = [base_time + timedelta(minutes=i) for i in range(n)]

# session boundary logic
session_ids = pd.Series([1]*100 + [2]*100)

df = pd.DataFrame({
    'timestamp': timestamps,
    'open': np.full(n, 100.0),
    'high': np.full(n, 100.0),
    'low': np.full(n, 100.0),
    'close': np.full(n, 100.0)
})

volatility = pd.Series(np.full(n, 0.002))
# target_multiplier = 3.0 -> target dist = 0.006 (CALL=100.60, PUT=99.40)
# stop_multiplier = 1.5 -> stop dist = 0.003 (CALL=99.70, PUT=100.30)

# TEST A: CALL TARGET only (T=0)
df.loc[1, 'open'] = 100.0
df.loc[5, 'high'] = 100.60

# TEST B: PUT TARGET only (T=10)
df.loc[11, 'open'] = 100.0
df.loc[15, 'low'] = 99.40

# TEST C: CALL TARGET + PUT STOP same candle (T=20)
df.loc[21, 'open'] = 100.0
df.loc[25, 'high'] = 101.0
df.loc[25, 'low'] = 99.80

# TEST D: PUT TARGET + CALL STOP same candle (T=30)
df.loc[31, 'open'] = 100.0
df.loc[35, 'low'] = 99.0
df.loc[35, 'high'] = 100.2

# TEST E: CALL STOP at T+3, PUT TARGET at T+8 (T=40)
df.loc[41, 'open'] = 100.0
df.loc[44, 'low'] = 99.70
df.loc[49, 'low'] = 99.40

# TEST F: PUT STOP at T+3, CALL TARGET at T+8 (T=50)
df.loc[51, 'open'] = 100.0
df.loc[54, 'high'] = 100.30
df.loc[59, 'high'] = 100.60

# TEST: CALL target + CALL stop same candle (T=60)
df.loc[61, 'open'] = 100.0
df.loc[65, 'high'] = 100.60
df.loc[65, 'low'] = 99.70

# TEST: PUT target + PUT stop same candle (T=70)
df.loc[71, 'open'] = 100.0
df.loc[75, 'low'] = 99.40
df.loc[75, 'high'] = 100.30

# TEST: TIMEOUT (T=80)
# T+15 hits target! Should be included.
df.loc[81, 'open'] = 100.0
df.loc[95, 'high'] = 100.60 
df.loc[96, 'high'] = 101.0 # T+16 ignored
df.loc[96, 'low'] = 99.0

# TEST: TIMEOUT pure (T=105)
# No barriers hit

# TEST: Shortened evaluation window (T=190)
df.loc[191, 'open'] = 100.0

df_original = df.copy()

labels_df = generate_triple_barrier_labels(
    df, 
    session_ids, 
    volatility,
    target_multiplier=3.0, 
    stop_multiplier=1.5, 
    lookahead_candles=15
)

# Immutable input
pd.testing.assert_frame_equal(df, df_original, check_dtype=False)

# TEST A Verification
assert labels_df['label'].iloc[0] == CALL
assert labels_df['call_outcome'].iloc[0] == "TARGET_HIT"

# TEST B Verification
assert labels_df['label'].iloc[10] == PUT
assert labels_df['put_outcome'].iloc[10] == "TARGET_HIT"

# TEST C Verification
assert labels_df['call_outcome'].iloc[20] == "TARGET_HIT"
assert labels_df['put_outcome'].iloc[20] == "STOPPED"
assert labels_df['label'].iloc[20] == CALL

# TEST D Verification
assert labels_df['put_outcome'].iloc[30] == "TARGET_HIT"
assert labels_df['call_outcome'].iloc[30] == "STOPPED"
assert labels_df['label'].iloc[30] == PUT

# TEST E Verification
assert labels_df['call_outcome'].iloc[40] == "STOPPED"
assert labels_df['put_outcome'].iloc[40] == "TARGET_HIT"
assert labels_df['label'].iloc[40] == PUT

# TEST F Verification
assert labels_df['put_outcome'].iloc[50] == "STOPPED"
assert labels_df['call_outcome'].iloc[50] == "TARGET_HIT"
assert labels_df['label'].iloc[50] == CALL

# Same-direction target+stop Verification (T=60)
assert labels_df['call_outcome'].iloc[60] == "STOPPED"
assert labels_df['label'].iloc[60] == NO_TRADE

# Same-direction target+stop Verification (T=70)
assert labels_df['put_outcome'].iloc[70] == "STOPPED"
assert labels_df['label'].iloc[70] == NO_TRADE

# T+15 Inclusion (T=80)
assert labels_df['label'].iloc[80] == CALL
assert labels_df['event_offset'].iloc[80] == 14

# Pure Timeout (T=105)
assert labels_df['label'].iloc[105] == NO_TRADE
assert labels_df['event_type'].iloc[105] == "TIMEOUT"

# Shortened Window (T=190)
assert labels_df['label'].iloc[190] == NO_TRADE
assert labels_df['event_type'].iloc[190] == "TIMEOUT"
assert labels_df['event_offset'].iloc[190] == 8

# Session Boundary (T=99)
assert pd.isna(labels_df['label'].iloc[99])

# Invalid Entry Prices Tests
df_invalid_entry = df.copy()

df_invalid_entry.loc[2, 'open'] = np.nan
df_invalid_entry.loc[3, 'open'] = np.inf
df_invalid_entry.loc[4, 'open'] = 0.0
df_invalid_entry.loc[5, 'open'] = -1.0

lbl_inv = generate_triple_barrier_labels(
    df_invalid_entry,
    session_ids,
    volatility,
    3.0,
    1.5,
    15
)

assert pd.isna(lbl_inv['label'].iloc[1])
assert pd.isna(lbl_inv['label'].iloc[2])
assert pd.isna(lbl_inv['label'].iloc[3])
assert pd.isna(lbl_inv['label'].iloc[4])

# Invalid Volatility Tests
vol_invalid = volatility.copy()
vol_invalid.iloc[0] = np.nan
vol_invalid.iloc[1] = 0.0
vol_invalid.iloc[2] = -0.1
lbl_vol = generate_triple_barrier_labels(df, session_ids, vol_invalid, 3.0, 1.5, 15)
assert pd.isna(lbl_vol['label'].iloc[0])
assert pd.isna(lbl_vol['label'].iloc[1])
assert pd.isna(lbl_vol['label'].iloc[2])

# Parameter Validations
try: generate_triple_barrier_labels(df, session_ids, volatility, -3.0, 1.5, 15); assert False
except ValueError: pass
try: generate_triple_barrier_labels(df, session_ids, volatility, np.nan, 1.5, 15); assert False
except ValueError: pass
try: generate_triple_barrier_labels(df, session_ids, volatility, 3.0, 1.5, 15.5); assert False
except ValueError: pass
try: generate_triple_barrier_labels(df, session_ids.iloc[1:], volatility, 3.0, 1.5, 15); assert False
except ValueError: pass
try: generate_triple_barrier_labels(df, session_ids, volatility.iloc[1:], 3.0, 1.5, 15); assert False
except ValueError: pass

# Both Targets AMBIGUOUS Test (Inverted Parameters)
df_ambig = df.copy()
df_ambig.loc[1, 'open'] = 100.0
df_ambig.loc[5, 'high'] = 100.30
df_ambig.loc[5, 'low'] = 99.70

lbl_ambig = generate_triple_barrier_labels(df_ambig, session_ids, volatility, 1.5, 3.0, 15)
assert lbl_ambig['label'].iloc[0] == NO_TRADE
assert lbl_ambig['event_type'].iloc[0] == "AMBIGUOUS"

# Future-Volatility Causality Test
volatility_B = volatility.copy()
volatility_B.iloc[1:] = 0.05
labels_B = generate_triple_barrier_labels(df, session_ids, volatility_B, 3.0, 1.5, 15)
cols_to_check = [
    'label',
    'event_type',
    'event_offset',
    'event_price',
    'call_outcome',
    'put_outcome',
    'entry_price',
    'target_price_call',
    'stop_price_call',
    'target_price_put',
    'stop_price_put'
]
pd.testing.assert_series_equal(labels_df[cols_to_check].iloc[0], labels_B[cols_to_check].iloc[0], check_dtype=False)

# Future-Price Causality Test
# Use an unmodified window at T=150
df_price_base = df.copy()
df_price_base.loc[155, 'high'] = 100.00
df_price_base.loc[155, 'low'] = 100.00

labels_price_base = generate_triple_barrier_labels(df_price_base, session_ids, volatility, 3.0, 1.5, 15)
assert labels_price_base['call_outcome'].iloc[150] == "TIMEOUT"

df_future_price = df_price_base.copy()
df_future_price.loc[155, 'high'] = 105.00 # change future price
labels_FP = generate_triple_barrier_labels(df_future_price, session_ids, volatility, 3.0, 1.5, 15)

assert labels_FP['call_outcome'].iloc[150] == "TARGET_HIT"

assert labels_FP['entry_price'].iloc[150] == labels_price_base['entry_price'].iloc[150]
assert labels_FP['target_price_call'].iloc[150] == labels_price_base['target_price_call'].iloc[150]
assert labels_FP['stop_price_call'].iloc[150] == labels_price_base['stop_price_call'].iloc[150]
assert labels_FP['target_price_put'].iloc[150] == labels_price_base['target_price_put'].iloc[150]
assert labels_FP['stop_price_put'].iloc[150] == labels_price_base['stop_price_put'].iloc[150]

print("V2 Triple-Barrier Label Final Hardening Validation PASSED.")
