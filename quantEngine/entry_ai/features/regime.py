import numpy as np


def add_regime_features(df, sessions):
    out = df.copy()
    close = out["close"]
    out["close_location"] = ((close - out["low"]) / (out["high"] - out["low"]).replace(0, np.nan)).fillna(.5)
    movement = close.groupby(sessions).diff().abs()
    path = movement.groupby(sessions).transform(lambda s: s.rolling(20).sum())
    out["trend_efficiency_20"] = close.groupby(sessions).diff(20) / path.replace(0, np.nan)
    atr_mean = out["atr_14"].groupby(sessions).transform(lambda s: s.rolling(20).mean())
    out["atr_expansion"] = out["atr_14"] / atr_mean.replace(0, np.nan)
    out["range_atr_ratio"] = out["candle_range"] / out["atr_14"].replace(0, np.nan)
    return out
