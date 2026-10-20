import pandas as pd

from .price import add_price_features
from .trend import add_trend_features
from .momentum import add_momentum_features
from .volatility import add_volatility_features


def generate_features(df: pd.DataFrame, session_ids: pd.Series) -> pd.DataFrame:
    """Generate causal base indicators used by the two classifier feature sets."""
    required = {"open", "high", "low", "close"}
    if not required.issubset(df.columns):
        raise ValueError(f"Missing candle columns: {sorted(required - set(df.columns))}")
    out = df.copy()
    if "timestamp" not in out:
        if not isinstance(out.index, pd.DatetimeIndex):
            raise ValueError("Missing timestamp")
        out["timestamp"] = out.index
    out["timestamp"] = pd.to_datetime(out["timestamp"], utc=True)
    out = out.sort_values("timestamp")
    sessions = session_ids.loc[out.index]
    add_price_features(out, sessions)
    add_trend_features(out, sessions)
    add_momentum_features(out, sessions)
    add_volatility_features(out, sessions)
    return out
