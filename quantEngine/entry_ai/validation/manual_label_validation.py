import pandas as pd
import numpy as np
from datetime import datetime, timedelta

from entry_ai.labeling.fixed_barrier import generate_fixed_barrier_labels
from entry_ai.labeling.label_config import CALL, PUT, NO_TRADE

print("Running V1 Fixed-Barrier Label Final Hardening Validation...")

# Create synthetic data
n = 200
base_time = datetime(2025, 1, 1, 9, 15)
timestamps = [base_time + timedelta(minutes=i) for i in range(n)]

# session boundary logic (change at index 100 to test session breaks)
session_ids = pd.Series([1]*100 + [2]*100)

df = pd.DataFrame({
    'timestamp': timestamps,
    'open': np.full(n, 100.0),
    'high': np.full(n, 100.0),
    'low': np.full(n, 100.0),
    'close': np.full(n, 100.0)
})

# entry = 100.0
# target_pct = 0.003  -> CALL target = 100.30, PUT target = 99.70
# stop_pct = 0.0015 -> CALL stop = 99.85, PUT stop = 100.15

# TEST A: CALL TARGET only (T=0)
df.loc[1, 'open'] = 100.0
df.loc[5, 'high'] = 100.30  # hits call target

# TEST B: PUT TARGET only (T=10)
df.loc[11, 'open'] = 100.0
df.loc[15, 'low'] = 99.70   # hits put target

# TEST C: CALL TARGET + PUT STOP same candle (T=20)
df.loc[21, 'open'] = 100.0
df.loc[25, 'high'] = 101.0  # hits call target and put stop
df.loc[25, 'low'] = 99.9    # does NOT hit call stop

# TEST D: PUT TARGET + CALL STOP same candle (T=30)
df.loc[31, 'open'] = 100.0
df.loc[35, 'low'] = 99.0   # hits put target and call stop
df.loc[35, 'high'] = 100.1 # does NOT hit put stop

# TEST E: CALL STOP at T+3, PUT TARGET at T+8 (T=40)
df.loc[41, 'open'] = 100.0
df.loc[44, 'low'] = 99.85   # T+3 -> CALL STOP (99.85)
df.loc[49, 'low'] = 99.70   # T+8 -> PUT TARGET (99.70)

# TEST F: PUT STOP at T+3, CALL TARGET at T+8 (T=50)
df.loc[51, 'open'] = 100.0
df.loc[54, 'high'] = 100.15 # T+3 -> PUT STOP (100.15)
df.loc[59, 'high'] = 100.30 # T+8 -> CALL TARGET (100.30)

# TEST: CALL target + CALL stop same candle (T=60)
df.loc[61, 'open'] = 100.0
df.loc[65, 'high'] = 100.30
df.loc[65, 'low'] = 99.85

# TEST: PUT target + PUT stop same candle (T=70)
df.loc[71, 'open'] = 100.0
df.loc[75, 'low'] = 99.70
df.loc[75, 'high'] = 100.15

# TEST: TIMEOUT (T=80)
# No barriers hit (flat at 100)
# Testing T+15 evaluation inclusion and T+16 exclusion
df.loc[81, 'open'] = 100.0
df.loc[95, 'high'] = 100.30 # T+15 hits target! Should be included.
df.loc[96, 'high'] = 101.0 # T+16 ignored (it would hit target, but it's too late)
df.loc[96, 'low'] = 99.0

# TEST: TIMEOUT pure (T=105)
# No barriers hit, session 2

# TEST: Shortened evaluation window (T=190)
# session ends at 199. So evaluation window is only 9 candles.
df.loc[191, 'open'] = 100.0
# No targets hit before dataset ends

df_original = df.copy()

labels_df = generate_fixed_barrier_labels(
    df, 
    session_ids, 
    target_pct=0.003, 
    stop_pct=0.0015, 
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
assert labels_df['event_offset'].iloc[40] == 8 

# TEST F Verification
assert labels_df['put_outcome'].iloc[50] == "STOPPED"
assert labels_df['call_outcome'].iloc[50] == "TARGET_HIT"
assert labels_df['label'].iloc[50] == CALL
assert labels_df['event_offset'].iloc[50] == 8

# Same-direction target+stop Verification (T=60)
assert labels_df['call_outcome'].iloc[60] == "STOPPED"
assert labels_df['label'].iloc[60] == NO_TRADE
assert labels_df['event_price'].iloc[60] == labels_df['stop_price_call'].iloc[60]

# Same-direction target+stop Verification (T=70)
assert labels_df['put_outcome'].iloc[70] == "STOPPED"
assert labels_df['label'].iloc[70] == NO_TRADE
# Tie-breaker picks earlier stop, if tied picks CALL stop
assert labels_df['event_price'].iloc[70] == labels_df['stop_price_call'].iloc[70]

# T+15 Inclusion (T=80)
assert labels_df['label'].iloc[80] == CALL
assert labels_df['event_offset'].iloc[80] == 14 # 14 is T+15

# Pure Timeout (T=105)
assert labels_df['label'].iloc[105] == NO_TRADE
assert labels_df['event_type'].iloc[105] == "TIMEOUT"
assert labels_df['event_price'].iloc[105] == 100.0 # final close
assert labels_df['event_offset'].iloc[105] == 14

# Shortened Window (T=190)
assert labels_df['label'].iloc[190] == NO_TRADE
assert labels_df['event_type'].iloc[190] == "TIMEOUT"
assert labels_df['event_offset'].iloc[190] == 8 # evaluates 191 to 199, 199 is T+9 (offset 8)
assert labels_df['evaluation_window_end_timestamp'].iloc[190] == df['timestamp'].iloc[199]

# Session Boundary (T=99)
# T=99, T+1=100. But session ends at 99! So no T+1 in the same session.
assert pd.isna(labels_df['label'].iloc[99])

# Invalid Entry Prices Tests
df_invalid_entry = df.copy()
df_invalid_entry.loc[2, 'open'] = np.nan
df_invalid_entry.loc[3, 'open'] = 0.0
df_invalid_entry.loc[4, 'open'] = -1.0
df_invalid_entry.loc[5, 'open'] = np.inf

lbl_inv = generate_fixed_barrier_labels(df_invalid_entry, session_ids, 0.003, 0.0015, 15)
assert pd.isna(lbl_inv['label'].iloc[1]) # T=1
assert pd.isna(lbl_inv['label'].iloc[2]) # T=2
assert pd.isna(lbl_inv['label'].iloc[3]) # T=3
assert pd.isna(lbl_inv['label'].iloc[4]) # T=4

# Invalid OHLC Tests
df_invalid_ohlc = df.copy()
df_invalid_ohlc.loc[2, 'high'] = np.nan
df_invalid_ohlc.loc[3, 'low'] = np.inf
df_invalid_ohlc.loc[4, 'high'] = 99.0 # High < Low
df_invalid_ohlc.loc[4, 'low'] = 100.0

lbl_ohlc = generate_fixed_barrier_labels(df_invalid_ohlc, session_ids, 0.003, 0.0015, 15)
# Because index 2, 3, 4 are invalid, any signal evaluating them (like T=0) should return NaN
assert pd.isna(lbl_ohlc['label'].iloc[0])

# Parameter Validations
try: generate_fixed_barrier_labels(df, session_ids, -0.003, 0.0015, 15); assert False
except ValueError: pass

try: generate_fixed_barrier_labels(df, session_ids, np.nan, 0.0015, 15); assert False
except ValueError: pass

try: generate_fixed_barrier_labels(df, session_ids, 0.003, 0.0, 15); assert False
except ValueError: pass

try: generate_fixed_barrier_labels(df, session_ids, 0.003, 0.0015, 15.5); assert False
except ValueError: pass

# Index Mismatch
try: generate_fixed_barrier_labels(df, session_ids.iloc[1:], 0.003, 0.0015, 15); assert False
except ValueError: pass

# Both Targets AMBIGUOUS Test
# Use target < stop to prevent stop hits.
df_ambig = df.copy()
df_ambig.loc[1, 'open'] = 100.0
df_ambig.loc[5, 'high'] = 100.15 # hits CALL target 
df_ambig.loc[5, 'low'] = 99.85   # hits PUT target 

lbl_ambig = generate_fixed_barrier_labels(df_ambig, session_ids, 0.0015, 0.003, 15)
assert lbl_ambig['label'].iloc[0] == NO_TRADE
assert lbl_ambig['event_type'].iloc[0] == "AMBIGUOUS"
assert pd.isna(lbl_ambig['event_price'].iloc[0])

print("V1 Fixed-Barrier Label Final Hardening Validation PASSED.")
