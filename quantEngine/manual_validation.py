import pandas as pd
import numpy as np
from entry_ai.session_utils import assign_session_id
from entry_ai.event_resolution import resolve_directional_trade, TradeOutcome
from entry_ai.labels import generate_entry_labels, LABEL_MAP

print("Running Basic Manual Validation...")

# --- 1. Session boundary tests ---
print("Validating session ID logic...")

# Test: Normal contiguous candles
timestamps = pd.date_range("2024-01-01 09:15", periods=5, freq="1min")
df_session = pd.DataFrame({'is_muhurat': [False]*5}, index=timestamps)
sessions = assign_session_id(df_session)
assert len(sessions.unique()) == 1, "Failed: Normal contiguous candles should have same session ID"

# Test: Large timestamp gap creates new session
timestamps = pd.to_datetime(["2024-01-01 09:15", "2024-01-01 09:16", "2024-01-01 11:00"]) # 104 min gap
df_session = pd.DataFrame(index=timestamps)
sessions = assign_session_id(df_session)
assert sessions.iloc[0] == sessions.iloc[1], "Failed: First two candles should share session"
assert sessions.iloc[1] != sessions.iloc[2], "Failed: Gap > 90m should create new session"

# Test: Changing is_muhurat alone does NOT create a new session
timestamps = pd.date_range("2024-01-01 09:15", periods=3, freq="1min")
df_session = pd.DataFrame({'is_muhurat': [False, True, False]}, index=timestamps)
sessions = assign_session_id(df_session)
assert len(sessions.unique()) == 1, "Failed: is_muhurat change should NOT create new session by itself"

print("Session validation OK.")

# --- 2. Event resolution tests ---
print("Validating event resolution...")

# Test: CALL target/stop logic
res_call_target = resolve_directional_trade("CALL", 100, np.array([101]), np.array([99.9]), 0.003, 0.0015)
assert res_call_target == TradeOutcome.TARGET_HIT, f"Failed: CALL target hit, got {res_call_target}"

res_call_stop = resolve_directional_trade("CALL", 100, np.array([100.1]), np.array([99.8]), 0.003, 0.0015)
assert res_call_stop == TradeOutcome.STOPPED, f"Failed: CALL stop hit, got {res_call_stop}"

# Test: PUT target/stop logic
res_put_target = resolve_directional_trade("PUT", 100, np.array([100.1]), np.array([99.6]), 0.003, 0.0015)
assert res_put_target == TradeOutcome.TARGET_HIT, f"Failed: PUT target hit, got {res_put_target}"

# Test: Same-candle target + stop returns STOPPED (CALL)
res_same = resolve_directional_trade("CALL", 100, np.array([101]), np.array([99]), 0.003, 0.0015)
# Target is 100.3, Stop is 99.85. High is 101, Low is 99. Both hit.
assert res_same == TradeOutcome.STOPPED, "Failed: Same-candle target+stop must be STOPPED"

print("Event resolution validation OK.")

# --- 3. Label rules (T+1 entry, bounds) ---
print("Validating labels (T+1 entry, session bounds, lookahead limits)...")

# Create 20 candles
timestamps = pd.date_range("2024-01-01 09:15", periods=20, freq="1min")
opens = np.full(20, 100.0)
highs = np.full(20, 100.1)
lows = np.full(20, 99.9)
closes = np.full(20, 100.0)

# Set T+15 target hit for CALL from T=0 (T=0 is 09:15)
# T=0 signal -> T+1 open=100. T+15 is index 15.
highs[15] = 100.4

df_labels = pd.DataFrame({'open': opens, 'high': highs, 'low': lows, 'close': closes}, index=timestamps)
sessions = assign_session_id(df_labels)

# Lookahead 15 means evaluating T+1 to T+15 (15 candles).
labels = generate_entry_labels(df_labels, sessions, target_pct=0.003, stop_pct=0.0015, lookahead_candles=15)
# T=0 evaluates up to index 15. High is 100.4 at index 15. Target hit!
assert labels.iloc[0] == LABEL_MAP['CALL'], "Failed: LOOKAHEAD_CANDLES=15 should evaluate T+15"

# Now test T+16 is NOT evaluated
highs[15] = 100.1 # Reset
highs[16] = 100.4 # T+16 hit
df_labels = pd.DataFrame({'open': opens, 'high': highs, 'low': lows, 'close': closes}, index=timestamps)
sessions = assign_session_id(df_labels)

labels = generate_entry_labels(df_labels, sessions, target_pct=0.003, stop_pct=0.0015, lookahead_candles=15)
assert labels.iloc[0] == LABEL_MAP['NO_TRADE'], f"Failed: T+16 should not be evaluated, got label={labels.iloc[0]}"

# Test Session boundary stops future evaluation
# Break session at index 10
timestamps_break = list(pd.date_range("2024-01-01 09:15", periods=10, freq="1min"))
timestamps_break += list(pd.date_range("2024-01-01 11:30", periods=10, freq="1min")) # gap creates new session
df_labels_break = pd.DataFrame({'open': opens, 'high': highs, 'low': lows, 'close': closes}, index=pd.to_datetime(timestamps_break))
sessions_break = assign_session_id(df_labels_break)

labels = generate_entry_labels(df_labels_break, sessions_break, target_pct=0.003, stop_pct=0.0015, lookahead_candles=15)
assert labels.iloc[0] == LABEL_MAP['NO_TRADE'], "Failed: Session boundary should stop future evaluation"
assert np.isnan(labels.iloc[9]), "Failed: No T+1 same-session candle should be NaN"

print("Label logic validation OK.")
print("All manual validations PASSED!")
