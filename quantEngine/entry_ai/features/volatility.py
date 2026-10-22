import pandas as pd
import numpy as np
from entry_ai.trading_calendar import indicator_groups, trading_prices

def _wilder_smoothing(s: pd.Series, window: int) -> pd.Series:
    """Calculates Wilder's Exponential Moving Average (WMA)."""
    alpha = 1 / window
    return s.ewm(alpha=alpha, adjust=False).mean()

def _calc_atr(high: pd.Series, low: pd.Series, close: pd.Series, window: int, normalization_close=None) -> pd.Series:
    """Calculates ATR normalized by close price."""
    prev_close = close.shift(1)
    tr1 = high - low
    tr2 = (high - prev_close).abs()
    tr3 = (low - prev_close).abs()
    
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    atr = _wilder_smoothing(tr, window)
    atr.iloc[:window] = np.nan
    
    # Normalize by close price to make it scale-invariant
    return atr / (close if normalization_close is None else normalization_close)

def add_volatility_features(df_out: pd.DataFrame, session_ids: pd.Series) -> None:
    """
    In-place calculation of volatility features.
    Required inputs: 'high', 'low', 'close', 'sma_20', 'log_return_1'
    """
    cl = df_out['close']

    groups = indicator_groups(df_out, session_ids)
    # ATR carries observed trading bars across market closures.
    # atr_14 = Wilder ATR(14) divided by current close
    atr_chunks = []
    for _, group in df_out.groupby(groups):
        adjusted_close = trading_prices(group, 'close')
        atr_chunks.append(_calc_atr(trading_prices(group, 'high'), trading_prices(group, 'low'), adjusted_close, 14,
                                   normalization_close=group['close']))
    df_out['atr_14'] = pd.concat(atr_chunks) if atr_chunks else pd.Series(index=df_out.index, dtype=float)
    
    # Bollinger Bands (Cross-session, based on SMA 20)
    # Re-calculate std_20 instead of relying on sma_20 only, but sma_20 is passed in via df_out
    std_20 = trading_prices(df_out, 'close').groupby(groups).transform(lambda x: x.rolling(20).std())
    
    upper = df_out['sma_20'] + (2 * std_20)
    lower = df_out['sma_20'] - (2 * std_20)
    
    # Avoid division by zero
    b_middle = df_out['sma_20'].replace(0, np.nan)
    df_out['bollinger_width'] = (upper - lower) / b_middle
    
    df_out['rolling_volatility_20'] = df_out['log_return_1'].groupby(groups).transform(lambda x: x.rolling(20).std())
    
    # realized_volatility_10 = sqrt(sum(log_return_1^2 over 10 candles)) (non-annualized)
    df_out['realized_volatility_10'] = df_out['log_return_1'].groupby(groups).transform(
        lambda x: np.sqrt((x ** 2).rolling(10).sum())
    )
