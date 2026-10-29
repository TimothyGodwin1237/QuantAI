"""Causal coordinates relative to an observed bullish or bearish setup.

Positive coordinates mean along the setup, not necessarily upward. Their
version is independent of the unchanged base-feature pipeline contract.
"""
import numpy as np
import pandas as pd


SETUP_RELATIVE_VERSION = "setup_relative_v1"
SETUP_RELATIVE_FEATURES = [
    "relative_velocity_3m", "relative_velocity_15m", "relative_velocity_60m",
    "relative_acceleration_3_vs_15", "relative_body_atr", "relative_wick_pressure",
    "relative_close_location", "relative_vwap_atr", "relative_trend_15m",
    "relative_ema_slope_15m", "relative_vwap_slope_15m", "relative_body_dominance_5m",
    "relative_breakout_freshness", "opening_ahead_clearance_atr",
    "opening_range_location", "previous_day_ahead_clearance_atr",
    "previous_day_behind_distance_atr",
]
SETUP_RELATIVE_SOURCE_FEATURES = [
    "price_action_side", "atr_pct", "return_3m", "return_15m", "return_60m",
    "signed_body_atr", "wick_pressure_atr", "close_location_signed", "vwap_atr",
    "structural_trend_15m", "structural_slope_15m", "structural_vwap_slope_15m",
    "body_dominance_5m", "fresh_breakout_signed", "opening_high_atr",
    "opening_low_atr", "pdh_atr", "pdl_atr",
]


def _ratio(numerator, denominator):
    """Finite degenerate denominators have zero geometry; missing inputs stay missing."""
    numerator, denominator = np.asarray(numerator, float), np.asarray(denominator, float)
    finite = np.isfinite(numerator) & np.isfinite(denominator)
    output = np.full_like(numerator, np.nan)
    output[finite & (denominator <= 0)] = 0.
    return np.divide(numerator, denominator, out=output, where=finite & (denominator > 0))


def build_setup_relative(frame):
    """Return the ordered 17 coordinates without fitting, rolling or changing rows.

    Warmup and malformed setup rows remain unavailable. No-setup rows have
    neutral coordinates only when all causal sources are available. The ahead
    level is ORH/PDH for CALL setups and ORL/PDL for PUT setups.
    """
    missing = [name for name in SETUP_RELATIVE_SOURCE_FEATURES if name not in frame]
    if missing:
        raise ValueError(f"Missing setup-relative source features: {missing}")
    source = frame[SETUP_RELATIVE_SOURCE_FEATURES].astype(float)
    side = source.price_action_side.to_numpy()
    valid = np.isfinite(source.to_numpy()).all(axis=1) & np.isin(side, [0., 1., 2.])
    sign = np.select([side == 0, side == 1, side == 2], [1., -1., 0.], default=np.nan)
    relative = pd.DataFrame(index=frame.index)
    for period in (3, 15, 60):
        relative[f"relative_velocity_{period}m"] = sign * _ratio(
            source[f"return_{period}m"], source.atr_pct * period)
    relative["relative_acceleration_3_vs_15"] = relative.relative_velocity_3m - relative.relative_velocity_15m
    for target, name in [
        ("relative_body_atr", "signed_body_atr"),
        ("relative_wick_pressure", "wick_pressure_atr"),
        ("relative_close_location", "close_location_signed"),
        ("relative_vwap_atr", "vwap_atr"),
        ("relative_trend_15m", "structural_trend_15m"),
        ("relative_ema_slope_15m", "structural_slope_15m"),
        ("relative_vwap_slope_15m", "structural_vwap_slope_15m"),
        ("relative_body_dominance_5m", "body_dominance_5m"),
        ("relative_breakout_freshness", "fresh_breakout_signed"),
    ]:
        relative[target] = sign * source[name]
    bullish = sign > 0
    relative["opening_ahead_clearance_atr"] = sign * np.where(
        bullish, source.opening_high_atr, source.opening_low_atr)
    relative["opening_range_location"] = sign * _ratio(
        source.opening_high_atr + source.opening_low_atr,
        source.opening_low_atr - source.opening_high_atr)
    relative["previous_day_ahead_clearance_atr"] = sign * np.where(bullish, source.pdh_atr, source.pdl_atr)
    relative["previous_day_behind_distance_atr"] = sign * np.where(bullish, source.pdl_atr, source.pdh_atr)
    relative = relative.loc[:, SETUP_RELATIVE_FEATURES]
    relative.loc[~valid, :] = np.nan
    return relative.replace([np.inf, -np.inf], np.nan)


def add_setup_relative_features(frame, sessions=None):
    """Append optional continuation coordinates to the shared feature frame."""
    out = frame.copy()
    out[SETUP_RELATIVE_FEATURES] = build_setup_relative(frame)
    return out
