import numpy as np
import pandas as pd
import pytest

from entry_ai.features.higher_timeframe import HTF_DIRECTION_FEATURES, add_higher_timeframe_features
from entry_ai.trading_calendar import add_trading_bar_context


def candles(days=("2025-01-24", "2025-01-27")):
    timestamps = pd.DatetimeIndex(np.concatenate([
        pd.date_range(day + " 09:15", periods=120, freq="min", tz="Asia/Kolkata") for day in days]))
    close = 22000 + np.arange(len(timestamps), dtype=float)
    frame = pd.DataFrame({"timestamp": timestamps, "open": close - .5, "high": close + 1,
                          "low": close - 1.5, "close": close, "volume": 0., "atr_14": 2. / close})
    return frame


def features(frame):
    frame = add_trading_bar_context(frame)
    sessions = pd.Series(pd.factorize(frame.timestamp.dt.date)[0], index=frame.index)
    return add_higher_timeframe_features(frame, sessions)


def test_higher_timeframe_bar_is_not_available_until_its_last_candle_closes():
    frame = candles()
    out = features(frame)
    assert out.loc[:12, "structural_vwap_15m"].isna().all()
    assert np.isnan(out.loc[13, "structural_vwap_15m"])
    # Index 14 = 09:29 open, known at 09:30. Zero NIFTY volume uses TWAP.
    assert out.loc[14, "structural_vwap_15m"] == pytest.approx((frame.loc[14, "close"] - frame.loc[:14, "close"].mean()) / 2)
    assert out.loc[15, "structural_vwap_15m"] == pytest.approx((frame.loc[15, "close"] - frame.loc[:14, "close"].mean()) / 2)
    assert out.loc[:13, "structural_trend_15m"].isna().all()
    assert out.loc[14, "structural_trend_15m"] == 0
    assert out.loc[29, "structural_trend_15m"] > 0
    assert out.loc[29, "structural_vwap_slope_15m"] > 0


def test_prefix_and_future_perturbation_preserve_all_earlier_htf_features():
    frame = candles()
    full = features(frame)
    for stop in [5, 14, 15, 18, 30, 120, 126, 135]:
        actual = features(frame.iloc[:stop])
        pd.testing.assert_frame_equal(actual[HTF_DIRECTION_FEATURES], full.iloc[:stop][HTF_DIRECTION_FEATURES])
    changed = frame.copy()
    changed.loc[19:, ["open", "high", "low", "close"]] *= 2
    changed.loc[19:, "volume"] = 1000.
    pd.testing.assert_frame_equal(features(changed).iloc[:19][HTF_DIRECTION_FEATURES], full.iloc[:19][HTF_DIRECTION_FEATURES])


def test_missing_minute_invalidates_bucket_and_never_compresses_it():
    frame = candles().drop(index=20)
    out = features(frame)
    # A hole resets HTF state; 09:30-09:44 remains incomplete, 09:45-09:59 is first full bucket.
    assert out.loc[21:43, "structural_vwap_15m"].isna().all()
    assert np.isfinite(out.loc[44, "structural_vwap_15m"])
    assert out.loc[44, "structural_trend_15m"] == 0
    assert out.loc[59, "structural_trend_15m"] > 0


def test_calendar_closure_and_opening_gap_do_not_change_intraday_htf_context():
    frame = candles()
    expected = features(frame)
    changed = frame.copy()
    changed.loc[120:, "timestamp"] += pd.Timedelta(days=7)
    changed.loc[120:, ["open", "high", "low", "close"]] += 2000
    changed["atr_14"] = 2 / changed.close
    actual = features(changed)
    np.testing.assert_allclose(actual[HTF_DIRECTION_FEATURES], expected[HTF_DIRECTION_FEATURES], equal_nan=True)
    assert actual.loc[120, "session_minute"] == 0
    assert np.isfinite(actual.loc[120:, HTF_DIRECTION_FEATURES].to_numpy()).all()


def test_price_scaling_preserves_signed_features_and_positive_volume_uses_vwap():
    frame = candles()
    frame.loc[:14, "volume"] = np.arange(1, 16)
    out = features(frame)
    typical = (frame.high + frame.low + frame.close) / 3
    vwap = np.average(typical.loc[:14], weights=frame.loc[:14, "volume"])
    assert out.loc[14, "structural_vwap_15m"] == pytest.approx((frame.loc[14, "close"] - vwap) / 2)
    scaled = frame.copy()
    scaled[["open", "high", "low", "close"]] *= 3
    np.testing.assert_allclose(features(scaled)[HTF_DIRECTION_FEATURES], out[HTF_DIRECTION_FEATURES], atol=1e-8, equal_nan=True)
    np.testing.assert_allclose(out.loc[14:, "body_dominance_15m"], .2)
