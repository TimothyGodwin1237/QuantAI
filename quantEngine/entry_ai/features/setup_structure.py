"""Observed setup clearance, impulse quality and pullback structure."""
import numpy as np
import pandas as pd

from entry_ai.trading_calendar import indicator_groups, trading_prices


SETUP_DIRECTION_FEATURES = [
    "previous_day_breakout_signed", "opening_clearance_alignment",
    "impulse_efficiency_15m", "pullback_depth_15m_signed", "pullback_followthrough_15m",
    "range_expansion_alignment_5m", "volume_expansion_alignment_5m",
    "fresh_breakout_signed", "room_to_barrier_signed", "wick_absorption_signed",
    "return_consistency_signed",
]
SETUP_MOVE_FEATURES = ["setup_range_expansion_5m", "setup_volume_expansion_5m", "impulse_efficiency_abs_15m"]


def add_setup_structure_features(frame, sessions):
    """Use only current/past observed candles, restarting at intraday gaps.

    NIFTY index candles frequently have zero volume. In that case range
    expansion is explicitly used as the activity proxy; it is not order flow.
    Range/volume ratios compare the current five bars with the preceding 20
    bars, so an expansion does not inflate its own reference denominator.
    """
    out = frame.copy()
    groups = indicator_groups(out, sessions.reindex(out.index))
    close = trading_prices(out, "close")
    high, low = trading_prices(out, "high"), trading_prices(out, "low")
    spread = high - low
    volume = pd.to_numeric(out.get("volume", pd.Series(0., index=out.index)), errors="coerce").fillna(0).clip(lower=0)

    def expansion(values):
        recent = values.groupby(groups).transform(lambda x: x.rolling(5).mean())
        prior = values.groupby(groups).transform(lambda x: x.shift(5).rolling(20).mean())
        return recent / prior.replace(0, np.nan)

    range_ratio = expansion(spread)
    volume_ratio = expansion(volume)
    out["setup_range_expansion_5m"] = range_ratio
    out["setup_volume_expansion_5m"] = volume_ratio.fillna(range_ratio)
    # The continuous signed slope retains directional strength; disagreeing
    # completed trends cancel rather than fabricating directional evidence.
    alignment = (np.tanh(out.structural_slope_5m) + np.tanh(out.structural_slope_15m)) / 2
    out["range_expansion_alignment_5m"] = range_ratio * alignment
    out["volume_expansion_alignment_5m"] = out.setup_volume_expansion_5m * alignment

    path = close.groupby(groups).diff().abs().groupby(groups).transform(lambda x: x.rolling(15).sum())
    impulse = close.groupby(groups).diff(15)
    efficiency = (impulse / path.replace(0, np.nan)).mask(path == 0, 0.)
    out["impulse_efficiency_15m"] = efficiency
    out["impulse_efficiency_abs_15m"] = efficiency.abs()
    leg_high = high.groupby(groups).transform(lambda x: x.rolling(15).max())
    leg_low = low.groupby(groups).transform(lambda x: x.rolling(15).min())
    leg_size = (leg_high - leg_low).replace(0, np.nan)
    sign = np.sign(out.structural_trend_15m)
    depth = pd.Series(np.where(sign >= 0, leg_high - close, close - leg_low), index=out.index) / leg_size
    depth = depth.clip(lower=0, upper=1)
    out["pullback_depth_15m_signed"] = depth * sign
    out["pullback_followthrough_15m"] = (1 - depth) * efficiency.abs() * sign
    out["previous_day_breakout_signed"] = out.pdh_atr.clip(lower=0) + out.pdl_atr.clip(upper=0)
    # Preserve the breakout sign while reducing clearance of an opposing trend.
    out["opening_clearance_alignment"] = out.opening_breakout_signed.where(
        out.opening_breakout_signed * sign >= 0, 0.)
    out.loc[out.opening_breakout_signed.isna() | sign.isna(), "opening_clearance_alignment"] = np.nan
    return add_followthrough_features(out, sessions)


def _consecutive_breakouts(side, groups):
    values, segments = np.asarray(side), np.asarray(groups)
    streak = np.zeros(len(values), dtype=float)
    for index, value in enumerate(values):
        previous = streak[index - 1] if index and segments[index] == segments[index - 1] else 0.
        streak[index] = previous + value if value and np.sign(previous) == value else value
    return streak


def add_followthrough_features(frame, sessions):
    """Measure freshness, nearby obstacles and absorption at the setup close.

    Rolling highs/lows exclude the setup candle; session levels include only
    preceding observed candles. No final daily high/low or future pivot is used.
    A lack of any observed obstacle is encoded as six ATR of open room, capped
    at the same value as a distant known obstacle, not as an invented price.
    """
    out = frame.copy()
    sessions = sessions.reindex(out.index)
    groups = indicator_groups(out, sessions)
    # Freshness restarts at both a new session and an intraday data hole.
    session_segments = (sessions.ne(sessions.shift()) | groups.ne(groups.shift())).cumsum()
    close = trading_prices(out, "close")
    high, low = trading_prices(out, "high"), trading_prices(out, "low")
    atr = (out.atr_14 * out.close).replace(0, np.nan)
    freshness = []
    for period in (15, 30):
        prior_high = high.groupby(groups).transform(lambda values: values.shift().rolling(period).max())
        prior_low = low.groupby(groups).transform(lambda values: values.shift().rolling(period).min())
        side = (close > prior_high).astype(int) - (close < prior_low).astype(int)
        streak = _consecutive_breakouts(side, session_segments)
        score = pd.Series(np.sign(streak) / np.maximum(np.abs(streak), 1.), index=out.index)
        freshness.append(score.where(prior_high.notna() & prior_low.notna()))
    out["fresh_breakout_signed"] = (freshness[0] + freshness[1]) / 2

    trend_sign = np.sign(out.structural_trend_15m)
    prior_session_high = out.high.groupby(sessions).cummax().groupby(sessions).shift()
    prior_session_low = out.low.groupby(sessions).cummin().groupby(sessions).shift()
    # Distances are level minus close; multiplying by the direction makes
    # resistance ahead of a CALL and support ahead of a PUT both positive.
    levels = pd.DataFrame({
        "session_high": (prior_session_high - out.close) / atr,
        "session_low": (prior_session_low - out.close) / atr,
        "pdh": -out.pdh_atr, "pdl": -out.pdl_atr,
        "opening_high": -out.opening_high_atr, "opening_low": -out.opening_low_atr,
    }, index=out.index).mul(trend_sign, axis=0)
    nearest = levels.where(levels >= 0).min(axis=1).fillna(6.).clip(upper=6.)
    out["room_to_barrier_signed"] = (nearest * trend_sign).where(
        levels.notna().any(axis=1) & trend_sign.notna())

    op = trading_prices(out, "open")
    upper = high - pd.concat([op, close], axis=1).max(axis=1)
    lower = pd.concat([op, close], axis=1).min(axis=1) - low
    rejection = (lower - upper).groupby(session_segments).transform(lambda values: values.rolling(3).sum())
    ranges = (high - low).groupby(session_segments).transform(lambda values: values.rolling(3).sum())
    aligned = np.sign(out.structural_trend_5m) == trend_sign
    absorption = ((rejection / ranges.replace(0, np.nan)) * trend_sign).clip(lower=0)
    out["wick_absorption_signed"] = (absorption * trend_sign).where(aligned, 0.)
    out.loc[ranges.isna() | trend_sign.isna() | out.structural_trend_5m.isna(), "wick_absorption_signed"] = np.nan

    velocities = pd.DataFrame({
        period: out[f"return_{period}m"] / (out.atr_14 * period)
        for period in (3, 5, 15, 30)
    }, index=out.index)
    absolute = velocities.abs().sum(axis=1, min_count=4)
    consistency = (velocities.sum(axis=1, min_count=4).abs() / absolute.replace(0, np.nan)).mask(absolute == 0, 0.)
    recent = (velocities[3] + velocities[5]) / 2
    baseline = (velocities[15].abs() + velocities[30].abs()) / 2
    acceleration = (recent.abs() / baseline.clip(lower=1e-9)).clip(upper=3.)
    out["return_consistency_signed"] = recent * consistency * (1 + acceleration) / 2
    return out
