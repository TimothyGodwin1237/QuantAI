import pandas as pd
import numpy as np
from entry_ai.features import generate_features, FEATURE_NAMES

print("Running Feature Engineering Manual Validation...")

# 1. Create a synthetic dataset
timestamps = pd.date_range("2024-01-01 09:15", periods=200, freq="1min", tz="UTC")
df = pd.DataFrame({
    'timestamp': timestamps,
    'open': np.linspace(100, 150, 200),
    'high': np.linspace(101, 151, 200),
    'low': np.linspace(99, 149, 200),
    'close': np.linspace(100.5, 150.5, 200),
    'session_progress_percent': np.linspace(0, 100, 200),
    'is_muhurat': [False] * 200
})
df_original = df.copy(deep=True)

# 2 sessions: indices 0-99, and 100-199
session_ids = pd.Series([1]*100 + [2]*100, index=df.index)

# Generate features
df_features = generate_features(df, session_ids)

# --- 1. Expected feature columns exist ---
missing = [f for f in FEATURE_NAMES if f not in df_features.columns]
assert len(missing) == 0, f"Missing features: {missing}"
print("1. All expected feature columns exist.")

# --- 2. Row count remains aligned with input ---
assert len(df) == len(df_features), "Row count changed"
print("2. Row count remains aligned.")

# --- 3. SMA/EMA calculations do not use future candles ---
# Check SMA_10 at index 9 (10th candle). Should match exact mean of 0-9.
expected_sma_10 = df['close'].iloc[0:10].mean()
assert np.isclose(df_features['sma_10'].iloc[9], expected_sma_10), "SMA calculation used future candles or is incorrect"
print("3. SMA/EMA do not use future candles.")

# --- 4. Session-reset indicators do not use previous-session candles ---
# rolling_return_5 at the start of session 2 (index 100)
# Index 100 is the 1st candle of session 2. A 5-period return should be NaN!
assert pd.isna(df_features['rolling_return_5'].iloc[100]), "Session reset indicator leaked from previous session!"
# Index 104 is the 5th candle of session 2. Still NaN because shift(5) requires 6 candles.
assert pd.isna(df_features['rolling_return_5'].iloc[104]), "Session reset indicator leaked!"
# Index 105 is the 6th candle. Should have a value.
assert not pd.isna(df_features['rolling_return_5'].iloc[105]), "Session reset indicator failed to calculate inside session"
print("4. Session-reset indicators strictly reset per session.")

# --- 5. Warm-up values are NaN rather than zero ---
assert pd.isna(df_features['sma_50'].iloc[10]), "Warm-up SMA is not NaN"
assert pd.isna(df_features['rsi_14'].iloc[5]), "Warm-up RSI is not NaN"
# Check they are not 0
assert df_features['sma_50'].iloc[10] != 0, "Warm-up should be NaN, not 0"
print("5. Warm-up values are NaN, not zero.")

# --- 6. Timestamp features use Asia/Kolkata ---
# 2024-01-01 09:15 UTC is 14:45 IST
first_hour = df_features['hour_of_day'].iloc[0]
first_minute = df_features['minute_of_hour'].iloc[0]
assert first_hour == 14 and first_minute == 45, f"Timezone mismatch: expected 14:45, got {first_hour}:{first_minute}"
print("6. Timestamp features use Asia/Kolkata timezone.")

# --- 7. Appending future candles does not change already calculated feature values ---
df_short = df.iloc[0:20].copy()
sessions_short = session_ids.iloc[0:20]
df_feat_short = generate_features(df_short, sessions_short)

# Compare index 15 between full dataset and short dataset
assert np.isclose(df_features['ema_10'].iloc[15], df_feat_short['ema_10'].iloc[15], equal_nan=True), "EMA changed when future candles were added"
assert np.isclose(df_features['rsi_14'].iloc[15], df_feat_short['rsi_14'].iloc[15], equal_nan=True), "RSI changed when future candles were added"
print("7. Appending future candles does not change historical feature values.")

# ADX causality test
df_short_adx = df.iloc[:80].copy()
sessions_short_adx = session_ids.iloc[:80]
df_features_short_adx = generate_features(df_short_adx, sessions_short_adx)

assert np.isclose(df_features['adx_14'].iloc[50], df_features_short_adx['adx_14'].iloc[50], equal_nan=True), "ADX changed when future candles were added"
print("ADX future-candle causality validation passed.")

# --- 8. No raw database values are modified ---
pd.testing.assert_frame_equal(df, df_original)
print("8. Input DataFrame was not modified.")

# --- 9. Check 41 features ---
assert len(FEATURE_NAMES) == 41, f"Expected 41 features, got {len(FEATURE_NAMES)}"
print("9. Exactly 41 features configured.")

# --- 10. RSI Edge Cases ---
df_rsi = pd.DataFrame({'close': [100.0] * 20}) # Flat
rsi_flat = generate_features(pd.DataFrame({
    'timestamp': pd.date_range("2024-01-01", periods=20),
    'open': df_rsi['close'], 'high': df_rsi['close'], 'low': df_rsi['close'], 'close': df_rsi['close'],
    'session_progress_percent': [0]*20, 'is_muhurat': [False]*20
}), pd.Series([1]*20))['rsi_14'].iloc[-1]
assert rsi_flat == 50.0, f"Flat RSI should be 50.0, got {rsi_flat}"

df_rsi_up = pd.DataFrame({'close': np.linspace(100, 120, 20)}) # Positive-only
rsi_up = generate_features(pd.DataFrame({
    'timestamp': pd.date_range("2024-01-01", periods=20),
    'open': df_rsi_up['close'], 'high': df_rsi_up['close'], 'low': df_rsi_up['close'], 'close': df_rsi_up['close'],
    'session_progress_percent': [0]*20, 'is_muhurat': [False]*20
}), pd.Series([1]*20))['rsi_14'].iloc[-1]
assert rsi_up == 100.0, f"Positive-only RSI should be 100.0, got {rsi_up}"

df_rsi_down = pd.DataFrame({'close': np.linspace(120, 100, 20)}) # Negative-only
rsi_down = generate_features(pd.DataFrame({
    'timestamp': pd.date_range("2024-01-01", periods=20),
    'open': df_rsi_down['close'], 'high': df_rsi_down['close'], 'low': df_rsi_down['close'], 'close': df_rsi_down['close'],
    'session_progress_percent': [0]*20, 'is_muhurat': [False]*20
}), pd.Series([1]*20))['rsi_14'].iloc[-1]
assert rsi_down == 0.0, f"Negative-only RSI should be 0.0, got {rsi_down}"

print("10. RSI edge cases (flat=50, up=100, down=0) verified.")

# --- 11. Realized Volatility Check ---
rv_10_val = df_features['realized_volatility_10'].iloc[-1]
log_rets = df_features['log_return_1'].iloc[-10:]
expected_rv = np.sqrt((log_rets ** 2).sum())
assert np.isclose(rv_10_val, expected_rv), "Realized volatility is not sqrt(sum(r^2))"
print("11. Realized volatility formula verified.")

# --- 12. Session-aware ADX Check ---
assert pd.isna(df_features['adx_14'].iloc[100]), "ADX did not reset at session boundary!"
assert pd.isna(df_features['adx_14'].iloc[125]), "ADX warm-up leaked across session! Should be NaN at index 125 (26th candle)"
assert not pd.isna(df_features['adx_14'].iloc[126]), "ADX failed to calculate after 27-period warm-up in new session."
print("12. ADX session reset verified.")

# --- 13. ADX and RSI Mathematical Validation ---
assert not np.isinf(df_features['adx_14']).any(), "ADX produced inf or -inf"
assert not np.isinf(df_features['rsi_14']).any(), "RSI produced inf or -inf"

# Verify RSI first valid value (index 14, 15th candle).
# gains/losses over indices 1 to 14.
gains = np.maximum(df['close'].diff().iloc[1:15], 0)
losses = np.maximum(-df['close'].diff().iloc[1:15], 0)
avg_gain_14 = gains.mean()
avg_loss_14 = losses.mean()
rs_14 = avg_gain_14 / avg_loss_14 if avg_loss_14 != 0 else np.nan
expected_rsi_14 = 100 - (100 / (1 + rs_14)) if avg_loss_14 != 0 else 100.0
assert np.isclose(df_features['rsi_14'].iloc[14], expected_rsi_14), "RSI initial seed is not the proper SMA of first 14 valid observations."

# The next RSI (index 15) should be smoothed
gain_15 = max(df['close'].iloc[15] - df['close'].iloc[14], 0)
loss_15 = max(-(df['close'].iloc[15] - df['close'].iloc[14]), 0)
avg_gain_15 = (avg_gain_14 * 13 + gain_15) / 14
avg_loss_15 = (avg_loss_14 * 13 + loss_15) / 14
rs_15 = avg_gain_15 / avg_loss_15 if avg_loss_15 != 0 else np.inf
expected_rsi_15 = 100.0 if avg_loss_15 == 0 and avg_gain_15 > 0 else 100 - (100 / (1 + rs_15))
assert np.isclose(df_features['rsi_14'].iloc[15], expected_rsi_15), "RSI subsequent value does not match Wilder recursive smoothing."

print("13. RSI mathematical validation passed (proper Wilder seeds and recursive smoothing verified).")

# --- 14. ADX Mathematical Validation ---
high_vals = [105.0]
low_vals = [95.0]
close_vals = [100.0]
for i in range(1, 40):
    if i % 2 == 0:
        high_vals.append(high_vals[-1] + 2.0)
        low_vals.append(low_vals[-1] - 1.0)
        close_vals.append(close_vals[-1] + 1.0)
    else:
        high_vals.append(high_vals[-1] + 1.0)
        low_vals.append(low_vals[-1] - 2.0)
        close_vals.append(close_vals[-1] - 1.0)

df_adx = pd.DataFrame({
    'timestamp': pd.date_range("2024-01-01", periods=40),
    'open': [100]*40, 'high': high_vals, 'low': low_vals, 'close': close_vals,
    'session_progress_percent': [0]*40, 'is_muhurat': [False]*40
})
df_features_adx = generate_features(df_adx, pd.Series([1]*40))

TRs = [high_vals[0] - low_vals[0]]
plus_DMs = [0.0]
minus_DMs = [0.0]

for i in range(1, 40):
    tr = max(high_vals[i] - low_vals[i], 
             abs(high_vals[i] - close_vals[i-1]), 
             abs(low_vals[i] - close_vals[i-1]))
    TRs.append(tr)
    
    up_m = high_vals[i] - high_vals[i-1]
    dn_m = low_vals[i-1] - low_vals[i]
    
    if up_m > dn_m and up_m > 0:
        plus_DMs.append(up_m)
    else:
        plus_DMs.append(0.0)
        
    if dn_m > up_m and dn_m > 0:
        minus_DMs.append(dn_m)
    else:
        minus_DMs.append(0.0)

smoothed_TR = [np.nan]*13 + [sum(TRs[:14])]
smoothed_plus_DM = [np.nan]*13 + [sum(plus_DMs[:14])]
smoothed_minus_DM = [np.nan]*13 + [sum(minus_DMs[:14])]

for i in range(14, 40):
    smoothed_TR.append(smoothed_TR[-1] - (smoothed_TR[-1]/14.0) + TRs[i])
    smoothed_plus_DM.append(smoothed_plus_DM[-1] - (smoothed_plus_DM[-1]/14.0) + plus_DMs[i])
    smoothed_minus_DM.append(smoothed_minus_DM[-1] - (smoothed_minus_DM[-1]/14.0) + minus_DMs[i])

DXs = [np.nan]*13
for i in range(13, 40):
    plus_di = 100.0 * (smoothed_plus_DM[i] / smoothed_TR[i]) if smoothed_TR[i] != 0 else 0.0
    minus_di = 100.0 * (smoothed_minus_DM[i] / smoothed_TR[i]) if smoothed_TR[i] != 0 else 0.0
    dx_den = plus_di + minus_di
    dx = 100.0 * abs(plus_di - minus_di) / dx_den if dx_den != 0 else 0.0
    DXs.append(dx)

ADXs = [np.nan]*26
initial_adx = np.mean(DXs[13:27])
ADXs.append(initial_adx)
for i in range(27, 40):
    ADXs.append((ADXs[-1] * 13.0 + DXs[i]) / 14.0)

# Verify Initial ADX (index 26)
assert np.isclose(df_features_adx['adx_14'].iloc[26], ADXs[26]), "Initial ADX does not match expected manual mean calculation"
# Verify Subsequent ADX (index 27)
assert np.isclose(df_features_adx['adx_14'].iloc[27], ADXs[27]), "Subsequent ADX does not match expected manual Wilder smoothing"

print("ADX Wilder mathematical validation passed.")

print("\nAll feature validations PASSED!")
