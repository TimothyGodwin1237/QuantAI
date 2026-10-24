import numpy as np
import pandas as pd
import pytest

from entry_ai.decision.setup_events import SETUP_CONTEXT_FEATURES, setup_event_mask
from entry_ai.features.feature_generator import build_causal_features
from entry_ai.features.setup_structure import SETUP_DIRECTION_FEATURES, SETUP_MOVE_FEATURES


def context(minutes=(30, 118, 119, 254, 255, 358, 359)):
    n = len(minutes)
    return pd.DataFrame({
        "price_action_side": np.zeros(n), "price_action_strength": np.ones(n),
        "structural_trend_5m": np.ones(n), "structural_trend_15m": np.ones(n),
        "structural_vwap_15m": np.ones(n), "structural_vwap_slope_15m": np.ones(n),
        "session_minute": minutes,
    })


def candles():
    timestamp = pd.DatetimeIndex(np.concatenate([
        pd.date_range(day + " 09:15", periods=120, freq="min", tz="Asia/Kolkata")
        for day in ["2025-01-23", "2025-01-24", "2025-02-03"]]))
    rng = np.random.default_rng(124)
    close = 22000 + rng.normal(1, 3, len(timestamp)).cumsum()
    op = np.r_[close[0] - 1, close[:-1]]
    return pd.DataFrame({"timestamp": timestamp, "open": op, "high": np.maximum(op, close) + 1,
                         "low": np.minimum(op, close) - 1, "close": close, "volume": 0.})


def test_setup_mask_uses_close_time_and_fails_closed_on_alignment_or_warmup():
    frame = context()
    np.testing.assert_array_equal(setup_event_mask(frame), [True, True, False, True, True, True, False])
    for field in ["structural_trend_5m", "structural_trend_15m", "structural_vwap_15m", "structural_vwap_slope_15m"]:
        changed = frame.copy()
        changed.loc[0, field] = -1
        changed.loc[1, field] = np.nan
        assert not setup_event_mask(changed)[:2].any()
    bearish = context((30, 31))
    bearish["price_action_side"] = 1
    bearish[["structural_trend_5m", "structural_trend_15m", "structural_vwap_15m", "structural_vwap_slope_15m"]] = -1
    assert setup_event_mask(bearish).all()
    bearish.loc[1, "price_action_side"] = 2
    np.testing.assert_array_equal(setup_event_mask(bearish), [True, False])


def test_setup_filter_has_no_outcome_dependency_and_rejects_bad_contracts():
    frame = context((30, 31, 32))
    frame["label"] = [0, 1, 2]
    expected = setup_event_mask(frame)
    frame["label"] = [-1, -1, -1]
    np.testing.assert_array_equal(setup_event_mask(frame.to_dict("list")), expected)
    frame["price_action_strength"] = [.7, .9, 3.1]
    np.testing.assert_array_equal(setup_event_mask(frame, .75, 3.), [False, True, False])
    with pytest.raises(ValueError, match="Missing setup"):
        setup_event_mask(frame.drop(columns=SETUP_CONTEXT_FEATURES[0]))
    with pytest.raises(ValueError, match="Maximum"):
        setup_event_mask(frame, .75, .5)
    with pytest.raises(ValueError, match="aligned"):
        setup_event_mask({**frame.to_dict("list"), "session_minute": [1]})


def test_setup_features_are_prefix_causal_and_zero_volume_uses_range_proxy():
    frame = candles()
    expected = build_causal_features(frame)
    columns = SETUP_DIRECTION_FEATURES + SETUP_MOVE_FEATURES
    for stop in [29, 120, 150, 265, 300]:
        actual = build_causal_features(frame.iloc[:stop])
        pd.testing.assert_frame_equal(actual[columns], expected.iloc[:stop][columns])
        np.testing.assert_array_equal(setup_event_mask(actual), setup_event_mask(expected.iloc[:stop]))
    changed = frame.copy()
    changed.loc[270:, ["open", "high", "low", "close"]] *= 3
    changed.loc[270:, "volume"] = 10000
    pd.testing.assert_frame_equal(build_causal_features(changed).loc[:269, columns], expected.loc[:269, columns])
    np.testing.assert_allclose(expected.setup_volume_expansion_5m, expected.setup_range_expansion_5m, equal_nan=True)


def test_setup_features_preserve_price_scale_and_reset_at_intraday_holes():
    frame = candles()
    expected = build_causal_features(frame)
    columns = SETUP_DIRECTION_FEATURES + SETUP_MOVE_FEATURES
    scaled = frame.copy()
    scaled[["open", "high", "low", "close"]] *= 7
    np.testing.assert_allclose(build_causal_features(scaled)[columns], expected[columns], atol=1e-8, equal_nan=True)
    changed = frame.drop(index=150)
    actual = build_causal_features(changed)
    assert actual.loc[151:174, "setup_range_expansion_5m"].isna().all()
    assert np.isfinite(actual.loc[175, "setup_range_expansion_5m"])
    assert actual.loc[151:165, "impulse_efficiency_15m"].isna().all()
    assert np.isfinite(actual.loc[166, "impulse_efficiency_15m"])
    assert not setup_event_mask(actual.loc[151:164]).any()
    # Changing elapsed closure length alone cannot change trading-bar features.
    changed = frame.copy()
    changed.loc[240:, "timestamp"] -= pd.Timedelta(days=7)
    np.testing.assert_allclose(build_causal_features(changed)[columns], expected[columns], atol=1e-8, equal_nan=True)
