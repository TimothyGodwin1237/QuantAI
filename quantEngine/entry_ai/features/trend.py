import pandas as pd
import numpy as np

def _wilder_adx_smoothing(s: pd.Series, window: int) -> pd.Series:
    """Proper Wilder's smoothing (sum initialization)."""
    out = np.full(len(s), np.nan)
    vals = s.to_numpy()
    
    valid_mask = ~np.isnan(vals)
    valid_indices = np.where(valid_mask)[0]
    if len(valid_indices) < window:
        return pd.Series(out, index=s.index)
        
    start_idx = valid_indices[window - 1]
    
    # Initial seed is the SUM of the first 'window' valid observations
    initial_sum = np.sum(vals[valid_indices[:window]])
    out[start_idx] = initial_sum
    
    prev = initial_sum
    for i in range(start_idx + 1, len(vals)):
        if np.isnan(vals[i]):
            continue
        prev = prev - (prev / window) + vals[i]
        out[i] = prev
        
    return pd.Series(out, index=s.index)

def _wilder_adx_final_smoothing(s: pd.Series, window: int) -> pd.Series:
    """Proper Wilder's smoothing (mean initialization). Same as RSI."""
    out = np.full(len(s), np.nan)
    vals = s.to_numpy()
    
    valid_mask = ~np.isnan(vals)
    valid_indices = np.where(valid_mask)[0]
    if len(valid_indices) < window:
        return pd.Series(out, index=s.index)
    
    start_idx = valid_indices[window - 1]
    
    initial_mean = np.mean(vals[valid_indices[:window]])
    out[start_idx] = initial_mean
    
    prev = initial_mean
    for i in range(start_idx + 1, len(vals)):
        if np.isnan(vals[i]):
            continue
        prev = (prev * (window - 1) + vals[i]) / window
        out[i] = prev
        
    return pd.Series(out, index=s.index)

def _calc_adx(high: pd.Series, low: pd.Series, close: pd.Series, window: int) -> pd.Series:
    """Calculates ADX."""
    # Step 1: True Range
    prev_close = close.shift(1)
    
    tr1 = high - low
    tr2 = (high - prev_close).abs()
    tr3 = (low - prev_close).abs()
    
    # For first candle of session, prev_close is NaN. We use TR = high - low deterministically.
    tr2[prev_close.isna()] = 0.0
    tr3[prev_close.isna()] = 0.0
    
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    
    # Step 2: Directional Movement
    up_move = high - high.shift(1)
    down_move = low.shift(1) - low
    
    plus_dm = np.where((up_move > down_move) & (up_move > 0), up_move, 0.0)
    minus_dm = np.where((down_move > up_move) & (down_move > 0), down_move, 0.0)
    
    plus_dm_series = pd.Series(plus_dm, index=high.index)
    minus_dm_series = pd.Series(minus_dm, index=low.index)
    
    # First candle +DM and -DM = 0
    plus_dm_series[up_move.isna()] = 0.0
    minus_dm_series[down_move.isna()] = 0.0
    
    # Step 3 & 4: Wilder Smoothing
    smoothed_tr = _wilder_adx_smoothing(tr, window)
    smoothed_plus_dm = _wilder_adx_smoothing(plus_dm_series, window)
    smoothed_minus_dm = _wilder_adx_smoothing(minus_dm_series, window)
    
    # Step 5: +DI and -DI
    # Handle zero denominator
    with np.errstate(divide='ignore', invalid='ignore'):
        plus_di = np.where(smoothed_tr == 0, 0.0, 100 * (smoothed_plus_dm / smoothed_tr))
        minus_di = np.where(smoothed_tr == 0, 0.0, 100 * (smoothed_minus_dm / smoothed_tr))
        
    plus_di_series = pd.Series(plus_di, index=high.index)
    minus_di_series = pd.Series(minus_di, index=low.index)
    
    plus_di_series[smoothed_tr.isna()] = np.nan
    minus_di_series[smoothed_tr.isna()] = np.nan
    
    # Step 6: DX
    dx_den = plus_di_series + minus_di_series
    dx = np.where(dx_den == 0, 0.0, 100 * (plus_di_series - minus_di_series).abs() / dx_den)
    dx_series = pd.Series(dx, index=high.index)
    dx_series[dx_den.isna()] = np.nan
    
    # Step 7 & 8: ADX
    adx = _wilder_adx_final_smoothing(dx_series, window)
    return adx

def add_trend_features(df_out: pd.DataFrame, session_ids: pd.Series) -> None:
    """
    In-place calculation of trend features.
    Required inputs: 'open', 'high', 'low', 'close'
    """
    hi = df_out['high']
    lo = df_out['low']
    cl = df_out['close']

    df_out['sma_5'] = cl.rolling(5).mean()
    df_out['sma_10'] = cl.rolling(10).mean()
    df_out['sma_20'] = cl.rolling(20).mean()
    df_out['sma_50'] = cl.rolling(50).mean()
    
    df_out['ema_5'] = cl.ewm(span=5, adjust=False).mean()
    df_out['ema_10'] = cl.ewm(span=10, adjust=False).mean()
    df_out['ema_20'] = cl.ewm(span=20, adjust=False).mean()
    df_out['ema_50'] = cl.ewm(span=50, adjust=False).mean()
    
    df_out['price_vs_sma_20'] = (cl - df_out['sma_20']) / df_out['sma_20']
    df_out['price_vs_ema_20'] = (cl - df_out['ema_20']) / df_out['ema_20']
    
    # EMA relationships (state features, 1 when EMA_fast > EMA_slow, not crossover events)
    df_out['ema_cross_5_10'] = (df_out['ema_5'] > df_out['ema_10']).astype(float)
    df_out['ema_cross_10_20'] = (df_out['ema_10'] > df_out['ema_20']).astype(float)
    
    ema_12 = cl.ewm(span=12, adjust=False).mean()
    ema_26 = cl.ewm(span=26, adjust=False).mean()
    df_out['macd'] = ema_12 - ema_26
    df_out['macd_signal'] = df_out['macd'].ewm(span=9, adjust=False).mean()
    df_out['macd_histogram'] = df_out['macd'] - df_out['macd_signal']
    
    # ADX (Session Reset)
    adx_chunks = []
    for _, group in df_out.groupby(session_ids):
        adx_chunks.append(_calc_adx(group['high'], group['low'], group['close'], 14))
    df_out['adx_14'] = pd.concat(adx_chunks)
