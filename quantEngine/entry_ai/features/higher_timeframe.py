"""Stationary higher-timeframe context from *completed* exchange-clock bars."""
import numpy as np
import pandas as pd

from entry_ai.trading_calendar import indicator_groups, trading_prices


HTF_DIRECTION_FEATURES = [
    "structural_trend_5m", "structural_trend_15m",
    "structural_slope_5m", "structural_slope_15m",
    "structural_vwap_15m", "structural_vwap_slope_15m",
    "body_dominance_5m",
]


def _completed_bars(frame, groups, minutes, frequency):
    # No resampling/forward-filled market prices: holidays create no synthetic
    # observations and an incomplete bucket never becomes a higher-timeframe bar.
    local = pd.to_datetime(frame.timestamp, utc=True).dt.tz_convert("Asia/Kolkata")
    close = trading_prices(frame, "close")
    typical = (trading_prices(frame, "high") + trading_prices(frame, "low") + close) / 3
    volume = pd.to_numeric(frame.get("volume", pd.Series(0., index=frame.index)), errors="coerce").fillna(0).clip(lower=0)
    source = pd.DataFrame({
        "segment": groups, "day": local.dt.date, "bucket": minutes // frequency,
        "minute": minutes, "position": np.arange(len(frame)), "close": close,
        "volume": volume, "weighted_price": typical * volume,
    }, index=frame.index)
    source = source.loc[minutes.between(0, 374)]
    bars = source.groupby(["segment", "day", "bucket"], sort=False).agg(
        first=("minute", "first"), last=("minute", "last"), count=("minute", "size"),
        position=("position", "last"), close=("close", "last"),
        twap=("close", "mean"), volume=("volume", "sum"), weighted_price=("weighted_price", "sum"),
    ).reset_index()
    bars = bars.loc[(bars["count"] == frequency)
                    & (bars["first"] % frequency == 0)
                    & (bars["last"] - bars["first"] == frequency - 1)].copy()
    bars["vwap"] = (bars.weighted_price / bars.volume.replace(0, np.nan)).fillna(bars.twap)
    return bars


def add_higher_timeframe_features(frame, sessions):
    """Map completed 5m/15m estimates onto the candle where they become known.

    Timestamps identify candle opens; the 09:29 one-minute candle completes at
    09:30, making the first 15-minute bar available at that input row. Current
    partial buckets cannot revise an earlier feature value. EMAs continue across
    observed sessions in gap-neutralized coordinates; intraday holes restart.
    """
    out = frame.copy()
    groups = indicator_groups(out, sessions.reindex(out.index))
    local = pd.to_datetime(out.timestamp, utc=True).dt.tz_convert("Asia/Kolkata")
    minutes = local.dt.hour * 60 + local.dt.minute - (9 * 60 + 15)
    out["session_minute"] = minutes  # Policy context only; excluded from Stage 2.
    close = trading_prices(out, "close")
    atr_points = (out.atr_14 * out.close).replace(0, np.nan)

    def as_of(values, bars):
        values_at_close = np.full(len(out), np.nan)
        values_at_close[bars.position.to_numpy(dtype=int)] = values.to_numpy()
        return pd.Series(values_at_close, index=out.index).groupby(groups).ffill()

    for frequency in (5, 15):
        bars = _completed_bars(out, groups, minutes, frequency)
        grouped = bars.groupby("segment", sort=False)
        fast = grouped.close.transform(lambda values: values.ewm(span=3, adjust=False).mean())
        slow = grouped.close.transform(lambda values: values.ewm(span=8, adjust=False).mean())
        out[f"structural_trend_{frequency}m"] = as_of(fast - slow, bars) / atr_points
        out[f"structural_slope_{frequency}m"] = as_of(fast.groupby(bars.segment).diff(), bars) / atr_points
        if frequency == 15:
            out["structural_vwap_15m"] = (close - as_of(bars.vwap, bars)) / atr_points
            out["structural_vwap_slope_15m"] = as_of(grouped.vwap.diff(), bars) / atr_points

        # OHLC body dominance is a price-action proxy, not exchange order flow.
        body = close - trading_prices(out, "open")
        spread = trading_prices(out, "high") - trading_prices(out, "low")
        body_sum = body.groupby(groups).transform(lambda values: values.rolling(frequency).sum())
        range_sum = spread.groupby(groups).transform(lambda values: values.rolling(frequency).sum())
        out[f"body_dominance_{frequency}m"] = (body_sum / range_sum.replace(0, np.nan)).mask(range_sum == 0, 0)

    out["htf_alignment_signed"] = (np.sign(out.structural_trend_5m) + np.sign(out.structural_trend_15m)) / 2
    return out
