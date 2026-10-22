import numpy as np
import pandas as pd
import pytest

from entry_ai.features.feature_generator import generate_features
from entry_ai.features.regime import add_regime_features
from entry_ai.features.specialist import (
    DIRECTION_FEATURES,
    add_specialist_features,
)
from entry_ai.features.classification import MOVE_FEATURES, add_classification_features


def candles():
    rng = np.random.default_rng(17)
    timestamp = pd.DatetimeIndex(np.concatenate([
        pd.date_range(f"2025-01-{day:02d} 03:45", periods=120, freq="min", tz="UTC")
        for day in [2, 3, 6]
    ]))
    close = 20_000 + rng.normal(0, 8, len(timestamp)).cumsum()
    op = close + rng.normal(0, 3, len(timestamp))
    frame = pd.DataFrame({
        "timestamp": timestamp, "open": op, "close": close,
        "high": np.maximum(op, close) + 4,
        "low": np.minimum(op, close) - 4,
        "volume": 100., "is_muhurat": False,
        "session_progress_percent": np.tile(np.arange(120) / 375 * 100, 3),
    })
    return frame, pd.Series(np.repeat(np.arange(3), 120), index=frame.index)


def features(frame, sessions):
    base = add_regime_features(generate_features(frame, sessions), sessions)
    return add_classification_features(add_specialist_features(base, sessions), sessions)


def test_features_remain_causal_when_future_prices_and_volume_change():
    frame, sessions = candles()
    expected = features(frame, sessions)
    changed = frame.copy()
    changed.loc[270:, ["open", "high", "low", "close"]] *= 1.1
    changed.loc[270:, "volume"] *= 20
    actual = features(changed, sessions)
    pd.testing.assert_frame_equal(
        expected.loc[:269, MOVE_FEATURES + DIRECTION_FEATURES],
        actual.loc[:269, MOVE_FEATURES + DIRECTION_FEATURES],
    )


def test_all_model_features_scale_invariant_without_double_normalization():
    frame, sessions = candles()
    base = add_regime_features(generate_features(frame, sessions), sessions)
    expected = add_classification_features(add_specialist_features(base, sessions), sessions)
    normalized = ["atr_14", "candle_range", "candle_body", "upper_wick", "lower_wick"]
    pd.testing.assert_frame_equal(expected[normalized], base[normalized])
    np.testing.assert_allclose(expected["candle_range"], (frame.high - frame.low) / frame.close)
    scaled = frame.copy()
    scaled[["open", "high", "low", "close"]] *= 7
    actual = features(scaled, sessions)
    np.testing.assert_allclose(
        expected[MOVE_FEATURES + DIRECTION_FEATURES],
        actual[MOVE_FEATURES + DIRECTION_FEATURES],
        atol=1e-8, equal_nan=True,
    )


def test_opening_breakout_measures_continuous_atr_distance_after_clock_range():
    frame, sessions = candles()
    frame = frame.iloc[:120].copy()
    sessions = sessions.iloc[:120]
    frame[["open", "close"]] = 100.
    frame["high"], frame["low"] = 101., 99.
    frame.loc[15, ["close", "high"]] = [103., 104.]
    frame.loc[16, ["close", "low"]] = [97., 96.]
    frame.loc[20, "high"] = 110.  # Must not alter the completed opening range.
    actual = features(frame, sessions)
    assert actual.loc[:14, "opening_breakout_signed"].isna().all()
    for row, points in [(15, 2.), (16, -2.), (17, 0.), (20, 0.)]:
        atr_points = actual.loc[row, "atr_14"] * actual.loc[row, "close"]
        assert actual.loc[row, "opening_breakout_signed"] == pytest.approx(points / atr_points)
    assert actual.loc[20, "opening_high_atr"] == pytest.approx(
        -1 / (actual.loc[20, "atr_14"] * actual.loc[20, "close"])
    )


def test_missing_opening_minute_does_not_shift_clock_range_or_invent_anchor():
    frame, sessions = candles()
    frame = frame.drop(index=8)
    sessions = sessions.drop(index=8)
    actual = features(frame, sessions)
    assert actual.loc[15:119, "opening_breakout_signed"].isna().all()
    assert actual.loc[135:239, "opening_breakout_signed"].notna().all()


def test_minute_returns_and_acceleration_do_not_compress_missing_minutes():
    frame, sessions = candles()
    frame = frame.drop(index=70)
    sessions = sessions.drop(index=70)
    actual = features(frame, sessions)
    assert np.isnan(actual.loc[71, "return_5m"])
    assert np.isnan(actual.loc[71, "ema_slope_5"])
    assert np.isnan(actual.loc[76, "momentum_acceleration"])
    assert actual.loc[76, "return_5m"] == pytest.approx(frame.loc[76, "close"] / frame.loc[71, "close"] - 1)
    # A genuine closure carries trading-bar history; a missing intraday minute does not.
    assert np.isfinite(actual.loc[120, "return_5m"])


def test_signed_interactions_match_direction_and_exclude_unsigned_inputs():
    frame, sessions = candles()
    actual = features(frame, sessions)
    expected = {
        "signed_atr_expansion_5m": actual.atr_expansion * np.sign(actual.return_5m),
        "signed_atr_expansion_15m": actual.atr_expansion * np.sign(actual.return_15m),
        "signed_adx_trend": actual.adx_14 * np.sign(actual.ema_5_vs_20),
        "signed_vol_breakout": actual.realized_volatility_10 * actual.close_location_signed,
    }
    for name, values in expected.items():
        assert name in DIRECTION_FEATURES
        np.testing.assert_allclose(actual[name], values, equal_nan=True)
        assert (actual[name].dropna() > 0).any()
        assert (actual[name].dropna() < 0).any()
    assert not set(MOVE_FEATURES) & set(DIRECTION_FEATURES)
