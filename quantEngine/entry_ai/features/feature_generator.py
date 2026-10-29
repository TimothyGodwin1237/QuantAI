import pandas as pd
from tqdm.auto import tqdm

from .price import add_price_features
from .trend import add_trend_features
from .momentum import add_momentum_features
from .volatility import add_volatility_features
from entry_ai.trading_calendar import add_trading_bar_context, FEATURE_PIPELINE_VERSION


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
    out = add_trading_bar_context(out.sort_values("timestamp"))
    sessions = session_ids.loc[out.index]
    add_price_features(out, sessions)
    add_trend_features(out, sessions)
    add_momentum_features(out, sessions)
    add_volatility_features(out, sessions)
    return out


def build_causal_features(data: pd.DataFrame, sessions=None, *, show_progress=False) -> pd.DataFrame:
    """Single training/replay feature path; inputs contain only candles seen so far."""
    from entry_ai.session_utils import assign_session_id
    from .regime import add_regime_features
    from .specialist import add_specialist_features
    from .classification import add_classification_features
    from .setup_relative import add_setup_relative_features

    sessions = assign_session_id(data) if sessions is None else sessions
    out = data
    # Replay stays silent by default; training and verification opt into bars.
    stages = [generate_features, add_regime_features, add_specialist_features,
              add_classification_features, add_setup_relative_features]
    for stage in tqdm(stages, desc="Generating features", unit="stage", leave=False,
                      dynamic_ncols=True, disable=None if show_progress else True):
        out = stage(out, sessions)
    return out
