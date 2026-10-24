"""Observed trading sessions, shared by historical training and candle replay.

Closed dates never receive synthetic candles. Intraday holes are data gaps, not
exchange holidays, and start a fresh indicator warmup segment.
"""
import pandas as pd

EXCHANGE_TIMEZONE = "Asia/Kolkata"
FEATURE_PIPELINE_VERSION = "session_aware_setups_v9"


def trading_dates(frame):
    return pd.to_datetime(frame["timestamp"], utc=True).dt.tz_convert(EXCHANGE_TIMEZONE).dt.date


def previous_trading_day_ohlc(frame):
    """Map each candle to the latest *observed* earlier trading date, causally."""
    days = trading_dates(frame)
    daily = frame.groupby(days, sort=True).agg(
        high=("high", "max"), low=("low", "min"), close=("close", "last"))
    previous = daily.shift(1)
    out = pd.DataFrame({name: days.map(previous[name]) for name in previous}, index=frame.index)
    out["trading_date"] = days.map(pd.Series(daily.index, index=daily.index).shift(1))
    return out


def add_trading_bar_context(frame):
    """Continue across closures; neutralize opening gaps for intraday indicators.

    An opening gap is known when that candle arrives. Subtracting its cumulative
    points preserves every observed intraday move, without adding a weekend's
    price jump to one-minute momentum/volatility. Actual prices remain untouched
    for labels, session levels and previous-day OHLC comparisons.
    """
    out = frame.copy()
    timestamp = pd.to_datetime(out["timestamp"], utc=True)
    if timestamp.isna().any() or timestamp.duplicated().any() or not timestamp.is_monotonic_increasing:
        raise ValueError("Trading candles require unique, increasing timestamps")
    days = trading_dates(out)
    new_day = days.ne(days.shift())
    discontinuity = (~new_day) & timestamp.diff().ne(pd.Timedelta(minutes=1))
    if "is_muhurat" in out:
        discontinuity |= out["is_muhurat"].ne(out["is_muhurat"].shift())
    out["_indicator_segment"] = discontinuity.cumsum().astype("int64")
    gap = (out["open"] - out["close"].shift()).where(new_day, 0).fillna(0)
    out["_session_gap_offset"] = gap.cumsum()
    for column in ["open", "high", "low", "close"]:
        out["_trading_" + column] = out[column] - out["_session_gap_offset"]
    return out


def indicator_groups(frame, sessions):
    return frame.get("_indicator_segment", sessions)


def trading_prices(frame, column):
    return frame.get("_trading_" + column, frame[column])


def trading_ema(frame, span, sessions):
    return trading_prices(frame, "close").groupby(indicator_groups(frame, sessions)).transform(
        lambda values: values.ewm(span=span, adjust=False).mean())
