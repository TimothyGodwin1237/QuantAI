import numpy as np
import pandas as pd
import pytest

from entry_ai.features.classification import MODEL_INPUT_FEATURES
from entry_ai.features.feature_generator import build_causal_features, generate_features
from entry_ai.features.classification import add_classification_features
from entry_ai.features.regime import add_regime_features
from entry_ai.features.specialist import add_specialist_features
from entry_ai.features.setup_relative import (
    SETUP_RELATIVE_FEATURES, SETUP_RELATIVE_SOURCE_FEATURES, SETUP_RELATIVE_VERSION,
    add_setup_relative_features, build_setup_relative,
)
from entry_ai.session_utils import assign_session_id
from entry_ai.trading_calendar import FEATURE_PIPELINE_VERSION
from entry_ai.verify_classification_run import independent_setup_relative_features
from test_trading_calendar import market_candles


def source_frame():
    frame = pd.DataFrame({name: np.arange(1., 6.) / 10 for name in SETUP_RELATIVE_SOURCE_FEATURES},
                         index=[5, 8, 13, 21, 34])
    frame["price_action_side"] = [0, 1, 2, 0, 1]
    frame["atr_pct"] = .001
    frame["opening_high_atr"] = [-1., -2., -1., .5, -3.]
    frame["opening_low_atr"] = [3., 1., 2., 4., -.5]
    frame["pdh_atr"] = [-2., -3., -2., 1., -5.]
    frame["pdl_atr"] = [4., 2., 3., 5., -.25]
    return frame


def test_finite_representation_matches_frozen_research_geometry_and_preserves_input():
    source = source_frame()
    before = source.copy(deep=True)
    result = build_setup_relative(source)
    assert list(result) == SETUP_RELATIVE_FEATURES
    assert len(result.columns) == 17
    pd.testing.assert_frame_equal(result, independent_setup_relative_features(source))
    pd.testing.assert_frame_equal(source, before)
    pd.testing.assert_frame_equal(add_setup_relative_features(source)[SETUP_RELATIVE_SOURCE_FEATURES], source)
    assert SETUP_RELATIVE_VERSION == "setup_relative_v1"


def test_direction_reflection_swaps_ahead_and_behind_levels():
    source = source_frame()
    reflected = source.copy()
    paired = {"pdh_atr", "pdl_atr", "opening_high_atr", "opening_low_atr"}
    odd = [name for name in SETUP_RELATIVE_SOURCE_FEATURES if name not in paired | {"price_action_side", "atr_pct"}]
    reflected[odd] = -source[odd]
    reflected["price_action_side"] = source.price_action_side.map({0: 1, 1: 0, 2: 2})
    for high, low in [("pdh_atr", "pdl_atr"), ("opening_high_atr", "opening_low_atr")]:
        reflected[high], reflected[low] = -source[low], -source[high]
    actual = build_setup_relative(source)
    pd.testing.assert_frame_equal(actual, build_setup_relative(reflected))
    assert actual.loc[8, "previous_day_ahead_clearance_atr"] == -2.
    assert actual.loc[8, "previous_day_behind_distance_atr"] == 3.
    assert actual.loc[34, "opening_ahead_clearance_atr"] == .5


def test_prefix_and_future_labels_do_not_change_earlier_coordinates():
    source = source_frame()
    full = build_setup_relative(source)
    pd.testing.assert_frame_equal(build_setup_relative(source.iloc[:3]), full.iloc[:3])
    changed = source.copy()
    changed.loc[21:, ["return_3m", "vwap_atr", "pdh_atr"]] *= 100
    changed["label"] = [0, 1, 2, 0, 1]
    changed["future_return"] = [10., -20., 30., -40., 50.]
    pd.testing.assert_frame_equal(build_setup_relative(changed).iloc[:3], full.iloc[:3])


def test_degenerate_finite_geometry_is_neutral_but_warmup_remains_missing():
    source = source_frame()
    source.loc[5, "atr_pct"] = 0
    source.loc[8, ["opening_high_atr", "opening_low_atr"]] = 0
    source.loc[21, "return_60m"] = np.nan
    source.loc[34, "vwap_atr"] = np.inf
    actual = build_setup_relative(source)
    assert actual.loc[5, "relative_velocity_3m"] == 0
    assert actual.loc[8, "opening_range_location"] == 0
    assert (actual.loc[13] == 0).all()
    assert actual.loc[[21, 34]].isna().all().all()
    source.loc[13, "pdh_atr"] = np.nan
    assert build_setup_relative(source).loc[13].isna().all()


@pytest.mark.parametrize("side", [-1, 3, np.nan, np.inf])
def test_invalid_setup_side_cannot_become_finite_inference(side):
    source = source_frame()
    source["price_action_side"] = source.price_action_side.astype(float)
    source.loc[5, "price_action_side"] = side
    assert build_setup_relative(source).loc[5].isna().all()


def test_missing_source_fails_with_explicit_schema_error():
    with pytest.raises(ValueError, match="Missing setup-relative source.*pdh_atr"):
        build_setup_relative(source_frame().drop(columns="pdh_atr"))


def test_full_shared_build_preserves_original_model_inputs_and_prefixes():
    candles = market_candles(["2024-08-12", "2024-08-13", "2024-08-14"])
    sessions = assign_session_id(candles)
    original = generate_features(candles, sessions)
    for stage in (add_regime_features, add_specialist_features, add_classification_features):
        original = stage(original, sessions)
    full = build_causal_features(candles, sessions)
    pd.testing.assert_frame_equal(full[MODEL_INPUT_FEATURES], original[MODEL_INPUT_FEATURES])
    assert FEATURE_PIPELINE_VERSION == "session_aware_setups_v9"
    ready = np.isfinite(full[SETUP_RELATIVE_FEATURES]).all(axis=1)
    assert ready.any()
    assert full[SETUP_RELATIVE_FEATURES].iloc[0].isna().all()
    pd.testing.assert_frame_equal(full.loc[ready, SETUP_RELATIVE_FEATURES],
                                  independent_setup_relative_features(original.loc[ready]))
    prefix = build_causal_features(candles.iloc[:256])
    pd.testing.assert_frame_equal(prefix[SETUP_RELATIVE_FEATURES], full.iloc[:256][SETUP_RELATIVE_FEATURES])
