import numpy as np
import pandas as pd

from .specialist import DIRECTION_FEATURES

MOVE_FEATURES = [
    "atr_pct", "atr_zscore_60m", "candle_range", "candle_body", "upper_wick",
    "lower_wick", "adx_14", "bollinger_width", "realized_volatility_10",
    "rolling_volatility_20", "atr_expansion", "range_atr_ratio",
]
MODEL_INPUT_FEATURES = list(dict.fromkeys(MOVE_FEATURES + DIRECTION_FEATURES))


def add_classification_features(features, sessions):
    out = features.copy()
    sessions = sessions.reindex(out.index)
    # The base ATR is already divided by close. Do not normalize it twice.
    out["atr_pct"] = out["atr_14"]
    atr = out["atr_pct"].groupby(sessions)
    mean = atr.transform(lambda values: values.rolling(60, min_periods=60).mean())
    std = atr.transform(lambda values: values.rolling(60, min_periods=60).std(ddof=0))
    timestamp = pd.to_datetime(out["timestamp"], utc=True)
    complete = timestamp - timestamp.groupby(sessions).shift(59) == pd.Timedelta(minutes=59)
    out["atr_zscore_60m"] = ((out["atr_pct"] - mean) / std.replace(0, np.nan)).mask(std == 0, 0).where(complete)
    return out
