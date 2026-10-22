import numpy as np
from entry_ai.trading_calendar import indicator_groups, trading_prices


def add_regime_features(df, sessions):
    out = df.copy()
    close = out["close"]
    out["close_location"] = ((close - out["low"]) / (out["high"] - out["low"]).replace(0, np.nan)).fillna(.5)
    groups = indicator_groups(out, sessions)
    adjusted = trading_prices(out, "close")
    movement = adjusted.groupby(groups).diff().abs()
    path = movement.groupby(groups).transform(lambda s: s.rolling(20).sum())
    out["trend_efficiency_20"] = (adjusted.groupby(groups).diff(20) / path.replace(0, np.nan)).mask(path == 0, 0)
    atr_mean = out["atr_14"].groupby(groups).transform(lambda s: s.rolling(20).mean())
    out["atr_expansion"] = out["atr_14"] / atr_mean.replace(0, np.nan)
    out["range_atr_ratio"] = out["candle_range"] / out["atr_14"].replace(0, np.nan)
    return out
