import pandas as pd
import numpy as np
from datetime import datetime, timedelta

from entry_ai.labeling.fixed_barrier import generate_fixed_barrier_labels
from entry_ai.labeling.label_config import CALL, PUT, NO_TRADE

print("Running V1 Fixed-Barrier Label Validation...")

# Create synthetic data
n = 150
base_time = datetime(2025, 1, 1, 9, 15)
timestamps = [base_time + timedelta(minutes=i) for i in range(n)]

# session boundary logic (change at index 50 to test session breaks)
session_ids = pd.Series([1]*50 + [2]*100)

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
df.loc[5, 'high'] = 101.0  # hits call target of 100.3 (0.3%)
df.loc[5, 'low'] = 99.9    # does not hit stop of 99.85

# Scenario 2: T=20 (Valid PUT target hit) evaluates idx 21 to 35
df.loc[21, 'open'] = 100.0
df.loc[25, 'low'] = 99.0   # hits put target of 99.7
df.loc[25, 'high'] = 100.1 # does not hit stop of 100.15

# Scenario 3: T=40 (Stop hit -> NO_TRADE) evaluates idx 41 to 55
# Wait, session 1 ends at idx 49, so evaluation window for T=40 is only 9 candles!
# Let's hit the stop at T+5 (idx 45)
df.loc[41, 'open'] = 100.0
df.loc[45, 'high'] = 101.0
df.loc[45, 'low'] = 99.0   # hits call stop (99.85) and put stop (100.15)

# Scenario 4: T=60 (Timeout -> NO_TRADE) evaluates idx 61 to 75
# No barriers hit, remains flat at 100.0
# Add T+16 exclusion test: target hit at T+16 (idx 76) should be ignored
df.loc[76, 'high'] = 101.0

# Scenario 5: T=80 (Same-candle target + stop -> STOPPED) evaluates idx 81 to 95
df.loc[81, 'open'] = 100.0
df.loc[85, 'high'] = 101.0
df.loc[85, 'low'] = 99.0   # hits targets and stops simultaneously

# Scenario 6: Invalid entry prices
df.loc[91, 'open'] = np.nan # T=90
df.loc[93, 'open'] = 0.0    # T=92
df.loc[95, 'open'] = -10.0  # T=94

# Scenario 7: CALL STOP before PUT TARGET
# T=100. evaluates 101 to 115.
# entry = 100.0
# call_stop = 99.85. put_target = 99.70
df.loc[101, 'open'] = 100.0
df.loc[104, 'low'] = 99.85   # T+3 (idx 104) -> CALL STOP hits (99.85)
df.loc[109, 'low'] = 99.70   # T+8 (idx 109) -> PUT TARGET hits (99.70)

# Scenario 8: PUT STOP before CALL TARGET
# T=120. evaluates 121 to 135.
# put_stop = 100.15. call_target = 100.30
df.loc[121, 'open'] = 100.0
df.loc[124, 'high'] = 100.15 # T+3 (idx 124) -> PUT STOP hits (100.15)
df.loc[129, 'high'] = 100.30 # T+8 (idx 129) -> CALL TARGET hits (100.30)


df_original = df.copy()

labels_df = generate_fixed_barrier_labels(
    df, 
    session_ids, 
    target_pct=0.003, 
    stop_pct=0.0015, 
    lookahead_candles=15
)

# 1. T+1 entry & 2. Entry price = OPEN[T+1]
assert labels_df['entry_timestamp'].iloc[0] == df['timestamp'].iloc[1]
assert labels_df['entry_price'].iloc[0] == df['open'].iloc[1]

# 6. Session boundary stops evaluation (T=49, T+1 is session 2)
assert pd.isna(labels_df['label'].iloc[49])

# Invalid entry prices produce NaN
assert pd.isna(labels_df['label'].iloc[90])
assert pd.isna(labels_df['label'].iloc[92])
assert pd.isna(labels_df['label'].iloc[94])

# 8. Fixed target calculation & 9. Fixed stop calculation
assert labels_df['target_price_call'].iloc[0] == df['open'].iloc[1] * (1 + 0.003)
assert labels_df['stop_price_call'].iloc[0] == df['open'].iloc[1] * (1 - 0.0015)

# 16. CALL target → CALL (T=0)
assert labels_df['label'].iloc[0] == CALL
assert labels_df['call_outcome'].iloc[0] == "TARGET_HIT"
assert labels_df['event_type'].iloc[0] == "TARGET_HIT"
assert labels_df['event_offset'].iloc[0] == 4 # T+5
assert labels_df['event_timestamp'].iloc[0] == df['timestamp'].iloc[5]

# 17. PUT target → PUT (T=20)
assert labels_df['label'].iloc[20] == PUT
assert labels_df['put_outcome'].iloc[20] == "TARGET_HIT"
assert labels_df['event_offset'].iloc[20] == 4 # T+5

# 18. Stop → NO_TRADE (T=40)
assert labels_df['label'].iloc[40] == NO_TRADE
assert labels_df['call_outcome'].iloc[40] == "STOPPED"
assert labels_df['put_outcome'].iloc[40] == "STOPPED"
assert labels_df['event_type'].iloc[40] == "STOPPED"
assert labels_df['event_offset'].iloc[40] == 4 # T+5

# 19. Timeout & T+16 Exclusion → NO_TRADE (T=60)
assert labels_df['label'].iloc[60] == NO_TRADE
assert labels_df['call_outcome'].iloc[60] == "TIMEOUT"
assert labels_df['event_offset'].iloc[60] == 14 # Timeout occurs at the end of window (14 offset)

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

# 23. Standard output schema exists
expected_columns = [
    'signal_timestamp', 'entry_timestamp', 'entry_price', 'volatility_at_signal',
    'target_price_call', 'stop_price_call', 'target_price_put', 'stop_price_put',
    'call_outcome', 'put_outcome', 'event_offset', 'event_timestamp', 'event_price', 'event_type',
    'evaluation_window_end_timestamp', 'evaluation_window_end_price',
    'evaluation_end_timestamp', 'evaluation_end_price', 'label', 'label_name'
]
missing_cols = [c for c in expected_columns if c not in labels_df.columns]
assert len(missing_cols) == 0, f"Missing standard columns: {missing_cols}"
assert pd.isna(labels_df['volatility_at_signal'].iloc[0]), "V1 should have NaN volatility"

print("V1 Fixed-Barrier Label Validation PASSED.")
