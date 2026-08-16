import pandas as pd
import numpy as np

def _wilder_smoothing(s: pd.Series, window: int) -> pd.Series:
    """Calculates Wilder's Exponential Moving Average (WMA)."""
    alpha = 1 / window
    return s.ewm(alpha=alpha, adjust=False).mean()

def _calc_atr(high: pd.Series, low: pd.Series, close: pd.Series, window: int) -> pd.Series:
    """Calculates ATR normalized by close price."""
    prev_close = close.shift(1)
    tr1 = high - low
    tr2 = (high - prev_close).abs()
    tr3 = (low - prev_close).abs()
    
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    atr = _wilder_smoothing(tr, window)
    atr.iloc[:window] = np.nan
    
    # Normalize by close price to make it scale-invariant
    return atr / close

def add_volatility_features(df_out: pd.DataFrame, session_ids: pd.Series) -> None:
    """
    In-place calculation of volatility features.
    Required inputs: 'high', 'low', 'close', 'sma_20', 'log_return_1'
    """
    cl = df_out['close']

    # ATR (Session Reset)
    # atr_14 = Wilder ATR(14) divided by current close
    atr_chunks = []
    for _, group in df_out.groupby(session_ids):
        atr_chunks.append(_calc_atr(group['high'], group['low'], group['close'], 14))
    df_out['atr_14'] = pd.concat(atr_chunks)
    
    # Bollinger Bands (Cross-session, based on SMA 20)
    # Re-calculate std_20 instead of relying on sma_20 only, but sma_20 is passed in via df_out
    std_20 = cl.rolling(20).std()
    
    df_out['bollinger_middle'] = df_out['sma_20']
    df_out['bollinger_upper'] = df_out['sma_20'] + (2 * std_20)
    df_out['bollinger_lower'] = df_out['sma_20'] - (2 * std_20)
    
    # Avoid division by zero
    b_middle = df_out['bollinger_middle'].replace(0, np.nan)
    df_out['bollinger_width'] = (df_out['bollinger_upper'] - df_out['bollinger_lower']) / b_middle
    
    b_range = (df_out['bollinger_upper'] - df_out['bollinger_lower']).replace(0, np.nan)
    df_out['bollinger_position'] = (cl - df_out['bollinger_lower']) / b_range
    
    # Volatility (Session Reset)
    annualization_factor = np.sqrt(252 * 375)
    df_out['rolling_volatility_20'] = df_out.groupby(session_ids, group_keys=False)['log_return_1'].apply(lambda x: x.rolling(20).std())
    
    # historical_volatility is an annualized version of the 20-candle rolling volatility measure
    df_out['historical_volatility'] = df_out['rolling_volatility_20'] * annualization_factor
    
    # realized_volatility_10 = sqrt(sum(log_return_1^2 over 10 candles)) (non-annualized)
    df_out['realized_volatility_10'] = df_out.groupby(session_ids, group_keys=False)['log_return_1'].apply(
        lambda x: np.sqrt((x ** 2).rolling(10).sum())
    )
