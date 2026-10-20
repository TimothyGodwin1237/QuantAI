import numpy as np
import pandas as pd

DIRECTION_FEATURES = [
    "signed_body_atr", "wick_pressure_atr", "close_location_signed", "rsi_centered",
    "macd_atr", "macd_histogram_atr", "ema_5_vs_20", "ema_20_vs_50", "ema_50_vs_200",
    "return_5m", "return_15m", "return_30m", "return_60m", "ema_slope_5", "ema_slope_20",
    "ema_slope_50", "ema_slope_200", "session_open_atr", "twap_atr", "vwap_atr",
    "opening_high_atr", "opening_low_atr", "opening_breakout_signed",
    "pdh_atr", "pdl_atr", "pdc_atr", "candle_streak_signed", "structure_streak_signed",
    "momentum_acceleration", "trend_efficiency_20", "signed_atr_expansion_5m",
    "signed_atr_expansion_15m", "signed_adx_trend", "signed_vol_breakout"]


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
    emas = {n: close.ewm(span=n, adjust=False).mean() for n in [5, 20, 50, 200]}
    for fast, slow in [(5, 20), (20, 50), (50, 200)]:
        out[f"ema_{fast}_vs_{slow}"] = (emas[fast] - emas[slow]) / atr_points
    elapsed_5 = timestamps - timestamps.groupby(sessions).shift(5)
    contiguous_5 = elapsed_5 == pd.Timedelta(minutes=5)
    for n, ema in emas.items():
        out[f"ema_slope_{n}"] = (ema.groupby(sessions).diff(5) / atr_points).where(contiguous_5)
    for n in [5, 15, 30, 60]:
        elapsed = timestamps - timestamps.groupby(sessions).shift(n)
        out[f"return_{n}m"] = close.groupby(sessions).pct_change(n, fill_method=None).where(
            elapsed == pd.Timedelta(minutes=n)
        )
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
    previous = out.groupby(day, sort=True).agg(high=("high", "max"), low=("low", "min"), close=("close", "last")).shift(1)
    for name, column in [("pdh", "high"), ("pdl", "low"), ("pdc", "close")]:
        out[name + "_atr"] = (close - day.map(previous[column])) / atr_points
    out["candle_streak_signed"] = signed_streak(close - out["open"], sessions)
    higher = out["high"].groupby(sessions).diff() > 0
    lower = out["low"].groupby(sessions).diff() < 0
    structure = higher.astype(int) - lower.astype(int)
    out["structure_streak_signed"] = signed_streak(structure, sessions)
    out["momentum_acceleration"] = out["return_5m"].groupby(sessions).diff(5).where(contiguous_5)
    out["signed_atr_expansion_5m"] = out["atr_expansion"] * np.sign(out["return_5m"])
    out["signed_atr_expansion_15m"] = out["atr_expansion"] * np.sign(out["return_15m"])
    out["signed_adx_trend"] = out["adx_14"] * np.sign(out["ema_5_vs_20"])
    out["signed_vol_breakout"] = out["realized_volatility_10"] * out["close_location_signed"]
    return out
