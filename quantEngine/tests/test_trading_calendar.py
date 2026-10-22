import json

import numpy as np
import pandas as pd
import pytest

from entry_ai.features.classification import MODEL_INPUT_FEATURES
from entry_ai.features.feature_generator import build_causal_features
from entry_ai.trading_calendar import add_trading_bar_context, previous_trading_day_ohlc
from entry_ai.training.classifiers import EntryClassifiers


def market_candles(dates):
    timestamp = pd.DatetimeIndex(np.concatenate([
        pd.date_range(day + " 09:15", periods=120, freq="min", tz="Asia/Kolkata") for day in dates]))
    rng = np.random.default_rng(54)
    close = 22000 + rng.normal(0, 4, len(timestamp)).cumsum()
    op = np.r_[close[0], close[:-1]]
    return pd.DataFrame({"timestamp": timestamp, "open": op, "high": np.maximum(op, close) + 2,
                         "low": np.minimum(op, close) - 2, "close": close, "volume": 100})


def test_long_holiday_and_weekend_use_previous_observed_day_without_warmup_restart():
    frame = market_candles(["2025-01-23", "2025-01-24", "2025-02-03"])
    previous = previous_trading_day_ohlc(frame)
    assert str(previous.loc[240, "trading_date"]) == "2025-01-24"
    assert previous.loc[240, "close"] == frame.loc[239, "close"]
    assert previous.loc[240, "high"] == frame.loc[120:239, "high"].max()
    actual = build_causal_features(frame)
    # At 09:30 the new opening range is available; history is already warm.
    assert np.isfinite(actual.loc[255:, MODEL_INPUT_FEATURES].to_numpy()).all()
    compressed = frame.copy()
    compressed.loc[240:, "timestamp"] -= pd.Timedelta(days=7)
    expected = build_causal_features(compressed)
    np.testing.assert_allclose(actual[MODEL_INPUT_FEATURES], expected[MODEL_INPUT_FEATURES], equal_nan=True)


def test_live_prefix_and_full_history_features_agree_across_closure():
    frame = market_candles(["2025-01-24", "2025-01-27", "2025-01-28"])
    full = build_causal_features(frame)
    for stop in [120, 136, 180, 256]:
        prefix = build_causal_features(frame.iloc[:stop])
        np.testing.assert_allclose(prefix[MODEL_INPUT_FEATURES], full.iloc[:stop][MODEL_INPUT_FEATURES], equal_nan=True)


def test_overnight_jump_does_not_become_one_minute_volatility_or_momentum():
    frame = market_candles(["2025-01-24", "2025-01-27"])
    # The Monday opening gap is distinct from observed minute movements.
    frame.loc[120:, ["open", "high", "low", "close"]] += 1000
    features = build_causal_features(frame)
    expected_delta = frame.loc[120, "close"] - frame.loc[120, "open"]
    assert features.loc[120, "log_return_1"] == pytest.approx(np.log1p(expected_delta / frame.loc[119, "close"]))
    assert features.loc[120, "atr_14"] < .001


def test_intraday_hole_restarts_indicators_and_recovers_without_compressing_time():
    frame = market_candles(["2025-01-24", "2025-01-27", "2025-01-28"]).drop(index=150)
    features = build_causal_features(frame)
    assert np.isnan(features.loc[151, "return_5m"])
    assert np.isnan(features.loc[156, "atr_14"])
    assert np.isfinite(features.loc[225:239, MODEL_INPUT_FEATURES].to_numpy()).all()


def test_atr_normalization_stays_finite_when_adjusted_coordinate_crosses_zero():
    frame = market_candles(["2025-01-24", "2025-01-27"])
    context = add_trading_bar_context(frame)
    from entry_ai.features.volatility import _calc_atr
    adjusted = context["_trading_close"] - context.loc[120, "_trading_close"]
    result = _calc_atr(context["_trading_high"] - context.loc[120, "_trading_close"],
                       context["_trading_low"] - context.loc[120, "_trading_close"], adjusted, 14,
                       normalization_close=frame["close"])
    assert np.isfinite(result.iloc[120])


def test_legacy_models_cannot_silently_consume_new_feature_semantics(tmp_path):
    (tmp_path / "metadata.json").write_text(json.dumps({"feature_pipeline_version": "legacy"}))
    with pytest.raises(ValueError, match="incompatible"):
        EntryClassifiers.load(tmp_path)
