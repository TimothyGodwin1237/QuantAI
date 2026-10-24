import numpy as np
import pandas as pd
from entry_ai.trading_calendar import indicator_groups, trading_prices, trading_ema, previous_trading_day_ohlc
from entry_ai.decision.price_action import add_price_action_context
from .higher_timeframe import HTF_DIRECTION_FEATURES, add_higher_timeframe_features
from .setup_structure import SETUP_DIRECTION_FEATURES, add_setup_structure_features

DIRECTION_FEATURES = [
    "signed_body_atr", "wick_pressure_atr", "close_location_signed", "rsi_centered",
    "macd_atr", "macd_histogram_atr", "ema_5_vs_20", "ema_20_vs_50", "ema_50_vs_200",
    "return_5m", "return_15m", "return_30m", "return_60m", "ema_slope_5", "ema_slope_20",
    "ema_slope_50", "ema_slope_200", "session_open_atr", "twap_atr", "vwap_atr",
    "opening_high_atr", "opening_low_atr", "opening_breakout_signed",
    "pdh_atr", "pdl_atr", "pdc_atr", "candle_streak_signed",
    "momentum_acceleration", "trend_efficiency_20", "signed_atr_expansion_5m",
    "signed_atr_expansion_15m", "signed_adx_trend", "signed_vol_breakout",
    "return_1m", "return_3m", "ema_3_vs_8", "momentum_turn_3", "breakout_5_atr",
    "pullback_high_5_atr", "bounce_low_5_atr", "price_action_strength_signed",
    *HTF_DIRECTION_FEATURES, *SETUP_DIRECTION_FEATURES]


def signed_streak(values, sessions):
    sign = np.sign(np.asarray(values))
    groups = np.asarray(sessions)
    result = np.zeros(len(sign))
    for i in range(len(sign)):
        previous = result[i-1] if i and groups[i] == groups[i-1] else 0
        result[i] = previous + sign[i] if sign[i] and np.sign(previous) == sign[i] else sign[i]
    return result


def add_specialist_features(features, sessions):
    out = features.copy()
    sessions = sessions.reindex(out.index)
    close = out["close"]
    timestamps = pd.to_datetime(out["timestamp"], utc=True)
    local = timestamps.dt.tz_convert("Asia/Kolkata")
    atr_points = (out["atr_14"] * close).replace(0, np.nan)
    # atr_14 and candle/wick inputs are already divided by close in the base generator.
    out["signed_body_atr"] = (close - out["open"]) / atr_points
    out["wick_pressure_atr"] = (out["lower_wick"] - out["upper_wick"]) / out["atr_14"]
    out["close_location_signed"] = 2 * out["close_location"] - 1
    out["rsi_centered"] = (out["rsi_14"] - 50) / 50
    out["macd_atr"] = out["macd"] / atr_points
    out["macd_histogram_atr"] = out["macd_histogram"] / atr_points
    groups = indicator_groups(out, sessions)
    adjusted = trading_prices(out, "close")
    emas = {n: trading_ema(out, n, sessions) for n in [5, 20, 50, 200]}
    for fast, slow in [(5, 20), (20, 50), (50, 200)]:
        out[f"ema_{fast}_vs_{slow}"] = (emas[fast] - emas[slow]) / atr_points
    for n, ema in emas.items():
        out[f"ema_slope_{n}"] = ema.groupby(groups).diff(5) / atr_points
    for n in [5, 15, 30, 60]:
        # n means observed trading minutes, never elapsed weekend/holiday minutes.
        out[f"return_{n}m"] = adjusted.groupby(groups).diff(n) / close.groupby(groups).shift(n)
    for n in [1, 3]:
        out[f"return_{n}m"] = adjusted.groupby(groups).diff(n) / close.groupby(groups).shift(n)
    out["ema_3_vs_8"] = (trading_ema(out, 3, sessions) - trading_ema(out, 8, sessions)) / atr_points
    out["momentum_turn_3"] = out["return_3m"].groupby(groups).diff(3)
    prior_high = trading_prices(out, "high").groupby(groups).transform(lambda x: x.shift().rolling(5).max())
    prior_low = trading_prices(out, "low").groupby(groups).transform(lambda x: x.shift().rolling(5).min())
    out["breakout_5_atr"] = ((adjusted - prior_high).clip(lower=0) + (adjusted - prior_low).clip(upper=0)) / atr_points
    out["pullback_high_5_atr"] = (adjusted - prior_high) / atr_points
    out["bounce_low_5_atr"] = (adjusted - prior_low) / atr_points
    position = out.groupby(sessions).cumcount()
    session_open = out["open"].groupby(sessions).transform("first")
    out["session_open_atr"] = (close - session_open) / atr_points
    twap = close.groupby(sessions).cumsum() / (position + 1)
    out["twap_atr"] = (close - twap) / atr_points
    volume = pd.to_numeric(out.get("volume", pd.Series(0., index=out.index)), errors="coerce").fillna(0).clip(lower=0)
    typical = (out["high"] + out["low"] + close) / 3
    cumulative_volume = volume.groupby(sessions).cumsum()
    vwap = (typical * volume).groupby(sessions).cumsum() / cumulative_volume.replace(0, np.nan)
    out["vwap_atr"] = (close - vwap.fillna(twap)) / atr_points
    day = local.dt.date
    minute = local.dt.hour * 60 + local.dt.minute
    opening_bar = minute.between(9 * 60 + 15, 9 * 60 + 29)
    # Anchor to the exchange clock, not the first observed rows after a data gap.
    # Incomplete opening ranges remain unavailable for the rest of that day.
    opening_count = opening_bar.astype(int).groupby(day).cumsum()
    opening_ready = (minute >= 9 * 60 + 30) & (opening_count == 15)
    opening_high = out["high"].where(opening_bar).groupby(day).cummax().groupby(day).ffill()
    opening_low = out["low"].where(opening_bar).groupby(day).cummin().groupby(day).ffill()
    out["opening_high_atr"] = ((close - opening_high) / atr_points).where(opening_ready)
    out["opening_low_atr"] = ((close - opening_low) / atr_points).where(opening_ready)
    out["opening_breakout_signed"] = (
        out["opening_high_atr"].clip(lower=0) + out["opening_low_atr"].clip(upper=0)
    )
    previous = previous_trading_day_ohlc(out)
    for name, column in [("pdh", "high"), ("pdl", "low"), ("pdc", "close")]:
        out[name + "_atr"] = (close - previous[column]) / atr_points
    out["candle_streak_signed"] = signed_streak(close - out["open"], sessions)
    higher = out["high"].groupby(sessions).diff() > 0
    lower = out["low"].groupby(sessions).diff() < 0
    structure = higher.astype(int) - lower.astype(int)
    out["structure_streak_signed"] = signed_streak(structure, sessions)
    out["momentum_acceleration"] = out["return_5m"].groupby(groups).diff(5)
    out["signed_atr_expansion_5m"] = out["atr_expansion"] * np.sign(out["return_5m"])
    out["signed_atr_expansion_15m"] = out["atr_expansion"] * np.sign(out["return_15m"])
    out["signed_adx_trend"] = out["adx_14"] * np.sign(out["ema_5_vs_20"])
    out["signed_vol_breakout"] = out["realized_volatility_10"] * out["close_location_signed"]
    return add_setup_structure_features(
        add_higher_timeframe_features(add_price_action_context(out, sessions), sessions), sessions)
