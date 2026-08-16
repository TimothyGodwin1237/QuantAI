import pandas as pd
import numpy as np
from datetime import datetime, timedelta

from entry_ai.labeling.triple_barrier import generate_triple_barrier_labels
from entry_ai.labeling.label_config import CALL, PUT, NO_TRADE

print("Running V2 Triple-Barrier Label Validation...")

# Create synthetic data
n = 150
base_time = datetime(2025, 1, 1, 9, 15)
timestamps = [base_time + timedelta(minutes=i) for i in range(n)]

session_ids = pd.Series([1]*150)
volatility = pd.Series(np.full(n, 0.002))

df = pd.DataFrame({
    'timestamp': timestamps,
    'open': np.full(n, 100.0),
    'high': np.full(n, 100.0),
    'low': np.full(n, 100.0),
    'close': np.full(n, 100.0)
})

# Setup specific scenarios without overlapping 15-candle windows

# Scenario 1: T=0 (Valid CALL target hit) evaluates idx 1 to 15
df.loc[1, 'open'] = 100.0
df.loc[5, 'high'] = 110.0  # hits call target

# Scenario 2: T=20 (Valid PUT target hit) evaluates idx 21 to 35
df.loc[21, 'open'] = 100.0
df.loc[25, 'low'] = 90.0   # hits put target

# Scenario 3: T=40 (Stop hit -> NO_TRADE) evaluates idx 41 to 55
df.loc[41, 'open'] = 100.0
df.loc[45, 'high'] = 101.0
df.loc[45, 'low'] = 99.0   # hits call stop and put stop

# Scenario 4: T=60 (Timeout -> NO_TRADE) evaluates idx 61 to 75
# No barriers hit, remains flat at 100.0
# Add T+16 exclusion test: target hit at T+16 (idx 76) should be ignored
df.loc[76, 'high'] = 110.0

# Scenario 5: T=80 (Same-candle target + stop -> STOPPED) evaluates idx 81 to 95
df.loc[81, 'open'] = 100.0
df.loc[85, 'high'] = 110.0
df.loc[85, 'low'] = 90.0   # hits targets and stops simultaneously

# Scenario 6: Invalid entry prices
df.loc[91, 'open'] = np.nan # T=90
df.loc[93, 'open'] = 0.0    # T=92
df.loc[95, 'open'] = -10.0  # T=94

# Volatility edge cases at arbitrary unused locations
volatility.loc[96] = np.nan
volatility.loc[97] = np.inf
volatility.loc[98] = 0.0
volatility.loc[99] = -0.001

# Scenario 7: CALL STOP before PUT TARGET
# T=100. evaluates 101 to 115.
# entry_price = 100.0
# stop_distance = 0.002 * 1.5 = 0.003
# call_stop = 99.70
# target_distance = 0.002 * 3.0 = 0.006
# put_target = 99.40
df.loc[101, 'open'] = 100.0
df.loc[104, 'low'] = 99.70  # T+3 (idx 104) -> CALL STOP hits
df.loc[109, 'low'] = 99.40  # T+8 (idx 109) -> PUT TARGET hits

# Scenario 8: PUT STOP before CALL TARGET
# T=120. evaluates 121 to 135.
# put_stop = 100.30
# call_target = 100.60
df.loc[121, 'open'] = 100.0
df.loc[124, 'high'] = 100.30 # T+3 (idx 124) -> PUT STOP hits
df.loc[129, 'high'] = 100.60 # T+8 (idx 129) -> CALL TARGET hits

df_original = df.copy()

labels_df = generate_triple_barrier_labels(
    df, 
    session_ids, 
    volatility,
    target_multiplier=3.0, 
    stop_multiplier=1.5, 
    lookahead_candles=15
)

# Parameter Validation Test
try:
    generate_triple_barrier_labels(df, session_ids, volatility, -1.0, 1.5, 15)
    assert False, "Failed to reject invalid target multiplier"
except ValueError:
    pass

# 1. T+1 entry & 2. Entry price = OPEN[T+1]
assert labels_df['entry_timestamp'].iloc[0] == df['timestamp'].iloc[1]
assert labels_df['entry_price'].iloc[0] == df['open'].iloc[1]

# 7. Volatility is taken from T
assert labels_df['volatility_at_signal'].iloc[0] == volatility.iloc[0]

# 8. NaN volatility → NaN label
assert pd.isna(labels_df['label'].iloc[96])
# 9. Infinite volatility → NaN label
assert pd.isna(labels_df['label'].iloc[97])
# 10. Zero volatility → NaN label
assert pd.isna(labels_df['label'].iloc[98])
# 11. Negative volatility → NaN label
assert pd.isna(labels_df['label'].iloc[99])

# Invalid entry prices produce NaN
assert pd.isna(labels_df['label'].iloc[90])
assert pd.isna(labels_df['label'].iloc[92])
assert pd.isna(labels_df['label'].iloc[94])

# 12-15. Dynamic calculations
entry = df['open'].iloc[1]
vol_0 = volatility.iloc[0]
tgt_dist = vol_0 * 3.0
stp_dist = vol_0 * 1.5
assert np.isclose(labels_df['target_price_call'].iloc[0], entry * (1 + tgt_dist))
assert np.isclose(labels_df['stop_price_call'].iloc[0], entry * (1 - stp_dist))
assert np.isclose(labels_df['target_price_put'].iloc[0], entry * (1 - tgt_dist))
assert np.isclose(labels_df['stop_price_put'].iloc[0], entry * (1 + stp_dist))

# 16. CALL target → CALL (T=0)
assert labels_df['label'].iloc[0] == CALL
assert labels_df['call_outcome'].iloc[0] == "TARGET_HIT"
assert labels_df['event_type'].iloc[0] == "TARGET_HIT"
assert labels_df['event_offset'].iloc[0] == 4
assert labels_df['event_timestamp'].iloc[0] == df['timestamp'].iloc[5]

# 17. PUT target → PUT (T=20)
assert labels_df['label'].iloc[20] == PUT
assert labels_df['put_outcome'].iloc[20] == "TARGET_HIT"

# 18. Stop → NO_TRADE (T=40)
assert labels_df['label'].iloc[40] == NO_TRADE
assert labels_df['call_outcome'].iloc[40] == "STOPPED"
assert labels_df['put_outcome'].iloc[40] == "STOPPED"
assert labels_df['event_type'].iloc[40] == "STOPPED"
assert labels_df['event_offset'].iloc[40] == 4
assert labels_df['event_timestamp'].iloc[40] == df['timestamp'].iloc[45]

# 19. Timeout & T+16 Exclusion → NO_TRADE (T=60)
assert labels_df['label'].iloc[60] == NO_TRADE
assert labels_df['call_outcome'].iloc[60] == "TIMEOUT"

# 20. Same-candle target + stop → STOPPED (T=80)
assert labels_df['call_outcome'].iloc[80] == "STOPPED"
assert labels_df['put_outcome'].iloc[80] == "STOPPED"
assert labels_df['label'].iloc[80] == NO_TRADE

# 21. CALL STOP before PUT TARGET → NO_TRADE (T=100)
assert labels_df['label'].iloc[100] == NO_TRADE
assert labels_df['event_type'].iloc[100] == "STOPPED"
assert labels_df['event_offset'].iloc[100] == 3 # T+3

# 22. PUT STOP before CALL TARGET → NO_TRADE (T=120)
assert labels_df['label'].iloc[120] == NO_TRADE
assert labels_df['event_type'].iloc[120] == "STOPPED"
assert labels_df['event_offset'].iloc[120] == 3 # T+3

# 22. Input data is not modified
pd.testing.assert_frame_equal(df, df_original, check_dtype=False)

# 23. Standard V2 output schema exists
expected_columns = [
    'signal_timestamp', 'entry_timestamp', 'entry_price', 'volatility_at_signal',
    'target_price_call', 'stop_price_call', 'target_price_put', 'stop_price_put',
    'call_outcome', 'put_outcome', 'event_offset', 'event_timestamp', 'event_price', 'event_type',
    'evaluation_window_end_timestamp', 'evaluation_window_end_price',
    'evaluation_end_timestamp', 'evaluation_end_price', 'label', 'label_name'
]
missing_cols = [c for c in expected_columns if c not in labels_df.columns]
assert len(missing_cols) == 0, f"Missing standard columns: {missing_cols}"
assert not pd.isna(labels_df['volatility_at_signal'].iloc[0]), "V2 must have volatility"

# 21. Future-Volatility Causality Test
volatility_A = pd.Series(np.full(n, 0.002))
volatility_B = pd.Series(np.full(n, 0.002))
volatility_B.iloc[1:] = 0.05 # Future is wildly different

labels_A = generate_triple_barrier_labels(df, session_ids, volatility_A, 3.0, 1.5, 15)
labels_B = generate_triple_barrier_labels(df, session_ids, volatility_B, 3.0, 1.5, 15)

assert labels_A['target_price_call'].iloc[0] == labels_B['target_price_call'].iloc[0], "Causality leak! Future volatility affected current barriers."
assert labels_A['stop_price_call'].iloc[0] == labels_B['stop_price_call'].iloc[0]

# 24. Future-Price Causality Test
df_B = df.copy()
# Change future prices entirely, but keep T and T+1 (entry) the same
df_B.loc[2:15, 'high'] = 10.0
df_B.loc[2:15, 'low'] = 5.0

labels_P_A = generate_triple_barrier_labels(df, session_ids, volatility, 3.0, 1.5, 15)
labels_P_B = generate_triple_barrier_labels(df_B, session_ids, volatility, 3.0, 1.5, 15)

# Verify barriers constructed at T are identical
assert labels_P_A['entry_price'].iloc[0] == labels_P_B['entry_price'].iloc[0]
assert labels_P_A['target_price_call'].iloc[0] == labels_P_B['target_price_call'].iloc[0]
assert labels_P_A['stop_price_call'].iloc[0] == labels_P_B['stop_price_call'].iloc[0]
assert labels_P_A['target_price_put'].iloc[0] == labels_P_B['target_price_put'].iloc[0]
assert labels_P_A['stop_price_put'].iloc[0] == labels_P_B['stop_price_put'].iloc[0]
# But the outcomes should differ
assert labels_P_A['call_outcome'].iloc[0] != labels_P_B['call_outcome'].iloc[0]

print("V2 Triple-Barrier Label Validation PASSED.")
