import pandas as pd
import numpy as np

def _wilder_rsi_smoothing(s: pd.Series, window: int) -> pd.Series:
    """Proper Wilder's smoothing (mean initialization)."""
    out = np.full(len(s), np.nan)
    vals = s.to_numpy()
    
    valid_mask = ~np.isnan(vals)
    valid_indices = np.where(valid_mask)[0]
    if len(valid_indices) < window:
        return pd.Series(out, index=s.index)
    
    start_idx = valid_indices[window - 1]
    
    # Initial seed is the mean of the first 'window' valid observations
    initial_mean = np.mean(vals[valid_indices[:window]])
    out[start_idx] = initial_mean
    
    prev = initial_mean
    for i in range(start_idx + 1, len(vals)):
        if np.isnan(vals[i]):
            continue
        prev = (prev * (window - 1) + vals[i]) / window
        out[i] = prev
        
    return pd.Series(out, index=s.index)

def _calc_rsi(series: pd.Series, window: int) -> pd.Series:
    """Calculates RSI for a given price series."""
    # First candle of session has no return, so diff() correctly yields NaN
    delta = series.diff()
    gain = delta.where(delta > 0, 0.0)
    loss = -delta.where(delta < 0, 0.0)
    
    # For first candle, delta is NaN, so gain and loss will be NaN
    # We want them to be NaN so _wilder_rsi_smoothing skips them
    gain[delta.isna()] = np.nan
    loss[delta.isna()] = np.nan
    
    avg_gain = _wilder_rsi_smoothing(gain, window)
    avg_loss = _wilder_rsi_smoothing(loss, window)
    
    rs = avg_gain / avg_loss
    rsi = 100 - (100 / (1 + rs))
    
    # Exact rules for edge cases
    conditions = [
        (avg_loss == 0) & (avg_gain > 0),
        (avg_gain == 0) & (avg_loss > 0),
        (avg_gain == 0) & (avg_loss == 0)
    ]
    choices = [100.0, 0.0, 50.0]
    
    rsi_adjusted = np.select(conditions, choices, default=rsi)
    rsi_series = pd.Series(rsi_adjusted, index=series.index)
    
    # Ensure warm-up NaN is preserved where avg_gain or avg_loss is NaN
    rsi_series[avg_gain.isna() | avg_loss.isna()] = np.nan
    return rsi_series

def add_momentum_features(df_out: pd.DataFrame, session_ids: pd.Series) -> None:
    """
    In-place calculation of momentum features.
    Required inputs: 'close'
    """
    cl = df_out['close']

    df_out['momentum_10'] = cl - cl.shift(10)
    df_out['roc_10'] = (cl - cl.shift(10)) / cl.shift(10) * 100.0

    # Session-reset features
    df_out['rsi_14'] = df_out.groupby(session_ids, group_keys=False)['close'].apply(lambda x: _calc_rsi(x, 14))
