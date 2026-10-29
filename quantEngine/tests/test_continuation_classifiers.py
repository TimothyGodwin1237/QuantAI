import json
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from entry_ai.features.classification import MODEL_INPUT_FEATURES
from entry_ai.features.setup_relative import SETUP_RELATIVE_SOURCE_FEATURES, add_setup_relative_features
from entry_ai.training.classifiers import EntryClassifiers
from entry_ai.verify_classification_run import independent_raw_scores, independent_scores, independent_setup_relative_features


RULE = {"minimum_strength": .75, "max_extension_from_vwap_atr": 6., "max_consecutive_bars": 6}


def training_frame(rows=600):
    rng = np.random.default_rng(42)
    names = list(dict.fromkeys(MODEL_INPUT_FEATURES + SETUP_RELATIVE_SOURCE_FEATURES))
    X = pd.DataFrame(rng.normal(size=(rows, len(names))), columns=names)
    X["price_action_side"] = np.arange(rows) % 2
    X.loc[::17, "price_action_side"] = 2
    sign = np.where(X.price_action_side == 0, 1., -1.)
    for name in ("structural_trend_5m", "structural_trend_15m", "structural_vwap_15m", "structural_vwap_slope_15m", "vwap_atr", "candle_streak_signed"):
        X[name] = sign
    X["session_minute"] = 45
    X["price_action_strength"] = 2.
    X["atr_pct"] = .001
    X["opening_high_atr"], X["opening_low_atr"] = -1., 2.
    X["timestamp"] = pd.date_range("2023-01-02T04:00Z", periods=rows, freq="min")
    y = X.price_action_side.to_numpy().copy()
    reverse = rng.random(rows) < .35
    y[reverse & (y != 2)] = 1 - y[reverse & (y != 2)]
    y[rng.random(rows) < .25] = 2
    return add_setup_relative_features(X), y


def test_continuation_fit_uses_setup_relative_target_and_exact_weights(monkeypatch):
    import entry_ai.training.classifiers as module
    fits = []
    class Capturing:
        def __init__(self, **kwargs):pass
        def fit(self, X, y, sample_weight):fits.append((X, y, sample_weight))
    monkeypatch.setattr(module.xgb, "XGBClassifier", Capturing)
    X, labels = training_frame()
    model = EntryClassifiers().fit(X, labels, setup_rule=RULE, direction_architecture="continuation")
    selected = model.setup_mask(X) & (labels != 2)
    expected = (labels[selected] == X.price_action_side.to_numpy()[selected]).astype(int)
    np.testing.assert_array_equal(fits[1][1], expected)
    np.testing.assert_array_equal(fits[1][0].index, X.index[selected])
    counts = np.bincount(expected, minlength=2)
    np.testing.assert_allclose(fits[1][2], len(expected)/(2*counts[expected]))
    assert len(model.direction_features) == 17
    assert fits[0][0].columns.tolist() == model.move_features
    with pytest.raises(ValueError, match="explicit causal setup rule"):
        EntryClassifiers().fit(X, labels, direction_architecture="continuation")


def test_continuation_mapping_precedes_call_calibration_and_unknown_setup_is_neutral():
    X, _ = training_frame(3)
    X["price_action_side"] = [0, 1, 2]
    X = add_setup_relative_features(X)
    model = EntryClassifiers()
    model.direction_architecture = "continuation"
    model.direction_features, model.model_input_features, _ = model.feature_schema("continuation")
    model.move_features = ["atr_pct"]
    model.stage1 = model.stage2 = SimpleNamespace(predict_proba=lambda data: np.tile([.2, .8], (len(data), 1)))
    model.calibration = {"stage2": {"method": "balanced_logit_offset", "slope": 1., "intercept": .4}}
    np.testing.assert_allclose(model.predict_raw_scores(X)[1], [.8, .2, .5])
    expected = model.apply_calibration(np.array([.8, .2, .5]), model.calibration["stage2"])
    expected[-1] = .5
    np.testing.assert_allclose(model.predict_scores(X)[1], expected)
    for actual, independent in zip(model.predict_scores(X), independent_scores(model, X)):
        np.testing.assert_allclose(actual, independent)
    corrupt = X.copy();corrupt.loc[0, "relative_body_atr"] += 1
    with pytest.raises(AssertionError):independent_scores(model, corrupt)


def test_roundtrip_rejects_wrong_target_schema_version_and_feature_order(tmp_path):
    X, y = training_frame()
    model = EntryClassifiers().fit(X, y, n_estimators=8, setup_rule=RULE, direction_architecture="continuation")
    model.save(tmp_path)
    loaded = EntryClassifiers.load(tmp_path)
    assert loaded.direction_architecture == "continuation"
    for a, b in zip(model.predict_scores(X), loaded.predict_scores(X)):np.testing.assert_array_equal(a, b)
    for a, b in zip(model.predict_raw_scores(X), independent_raw_scores(loaded, X)):np.testing.assert_array_equal(a, b)
    meta_path = tmp_path/"metadata.json";original=json.loads(meta_path.read_text())
    for key,value in (("direction_architecture","unknown"),("direction_feature_version","v0"),
            ("stage2_features",original["stage2_features"][::-1]),("artifact_schema_version",1),
            ("classes",{"stage1":["NO_TRADE","MOVE"],"stage2":["PUT","CALL"]})):
        changed={**original,key:value};meta_path.write_text(json.dumps(changed))
        with pytest.raises(ValueError):EntryClassifiers.load(tmp_path)
    meta_path.write_text(json.dumps(original))


def test_independent_geometry_handles_warmup_and_matches_shared_features():
    X,_ = training_frame()
    expected=independent_setup_relative_features(X)
    pd.testing.assert_frame_equal(X[list(expected)],expected)
    X.loc[0,"return_60m"]=np.nan
    assert independent_setup_relative_features(X).iloc[0].isna().all()
