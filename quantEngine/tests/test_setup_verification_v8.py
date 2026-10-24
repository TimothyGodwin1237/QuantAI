"""Independent setup-scoped fitting, calibration, and integrity checks."""
from dataclasses import asdict

import numpy as np
import pandas as pd
import pytest

from entry_ai.decision.setup_events import setup_event_mask
from entry_ai.features.classification import MODEL_INPUT_FEATURES
from entry_ai.training.classifiers import EntryClassifiers
from entry_ai.verify_classification_run import (
    independent_acceptance, independent_decisions, independent_setup_mask,
)


def setup_context(size=16):
    frame = pd.DataFrame(np.ones((size, len(MODEL_INPUT_FEATURES))), columns=MODEL_INPUT_FEATURES)
    frame.index = np.arange(size) * 7 + 3
    frame["price_action_side"] = np.arange(size) % 2
    frame["price_action_strength"] = 1.
    sign = np.where(frame.price_action_side == 0, 1., -1.)
    for name in ["structural_trend_5m", "structural_trend_15m", "structural_vwap_15m", "structural_vwap_slope_15m"]:
        frame[name] = sign
    frame["session_minute"] = 60.
    frame["timestamp"] = pd.date_range("2024-01-05T04:45Z", periods=size, freq="min")
    return frame


def test_independent_setup_predicate_boundary_and_missing_context():
    frame = setup_context()
    frame["session_minute"] = [-1, 0, 118, 119, 253, 254, 358, 359, 60, 60, 60, 60, 60, 60, 60, 60]
    frame.loc[frame.index[8], "price_action_side"] = 2
    frame.loc[frame.index[9], "price_action_strength"] = .749
    frame.loc[frame.index[10], "structural_trend_5m"] = -1.
    frame.loc[frame.index[11], "structural_vwap_15m"] = 0.
    frame.loc[frame.index[12], "structural_vwap_slope_15m"] = np.nan
    frame.loc[frame.index[13], "price_action_strength"] = 3.001
    frame.loc[frame.index[14], "price_action_strength"] = 3.
    frame.loc[frame.index[15], "price_action_strength"] = .75
    rule = {"minimum_strength": .75, "maximum_strength": 3.}
    expected = [False, True, True, False, False, True, True, False,
                False, False, False, False, False, False, True, True]
    np.testing.assert_array_equal(independent_setup_mask(frame, rule), expected)
    np.testing.assert_array_equal(setup_event_mask(frame, **rule), expected)
    for name in ["structural_trend_5m", "price_action_side", "session_minute"]:
        with pytest.raises(ValueError):
            independent_setup_mask(frame.drop(columns=name), rule)
        with pytest.raises(ValueError):
            setup_event_mask(frame.drop(columns=name), **rule)


def test_fitting_excludes_nonsetup_labels_and_preserves_exact_balanced_weights(monkeypatch):
    import entry_ai.training.classifiers as module
    captured = []

    class Capture:
        def __init__(self, **kwargs):
            pass

        def fit(self, frame, labels, sample_weight):
            captured.append((frame.index.to_numpy(), labels.copy(), sample_weight.copy()))

    monkeypatch.setattr(module.xgb, "XGBClassifier", Capture)
    frame = setup_context(12)
    frame.loc[frame.index[::3], "session_minute"] = 180
    labels = np.array([1, 0, 1, 0, 2, 0, 2, 1, 2, 1, 0, 1])
    rule = {"minimum_strength": .75}
    expected = independent_setup_mask(frame, rule)
    fitted = EntryClassifiers().fit(frame, labels, setup_rule=rule)
    assert fitted.trigger_conditioned
    assert fitted.training_rows == {"stage1": 8, "stage2": 6}
    for record, keep, targets in zip(captured, [expected, expected & (labels != 2)],
                                      [(labels != 2).astype(int), (labels == 0).astype(int)]):
        index, target, weight = record
        np.testing.assert_array_equal(index, frame.index[keep])
        np.testing.assert_array_equal(target, targets[keep])
        count = np.bincount(target, minlength=2)
        np.testing.assert_allclose(weight, len(target) / (2 * count[target]))
    changed = labels.copy()
    changed[~expected] = (changed[~expected] + 1) % 3
    EntryClassifiers().fit(frame, changed, setup_rule=rule)
    for first, second in zip(captured[:2], captured[2:]):
        for a, b in zip(first, second):
            np.testing.assert_array_equal(a, b)


def test_calibration_uses_same_setup_distribution_without_inventing_confidence():
    frame = setup_context(300)
    frame.loc[frame.index[::3], "session_minute"] = 180
    labels = np.tile([0, 1, 2], 100)
    model = EntryClassifiers()
    model.trigger_conditioned = True
    model.setup_rule = {"minimum_strength": .75}
    model.predict_raw_scores = lambda values: (np.full(len(values), .5), np.full(len(values), .5))
    model.calibrate(frame, labels, horizon=20)
    assert model.calibration["stage1"]["rows"] == 200
    assert model.calibration["stage2"]["rows"] == 100
    # Insufficient chronological audit support must retain honest identity scores.
    assert model.calibration["stage1"]["method"] == "identity"
    assert model.calibration["stage2"]["method"] == "identity"
    raw = np.array([.45, .5, .55])
    np.testing.assert_array_equal(model.apply_calibration(raw, model.calibration["stage2"]), raw)


def test_setup_policy_scalar_audit_preserves_confirmation_cooldown_and_vetoes():
    from entry_ai.decision.classification_policy import ConfidencePolicy, confidence_decisions
    frame = setup_context(12)
    frame["price_action_side"] = [0] * 6 + [1] * 6
    for name in ["structural_trend_5m", "structural_trend_15m", "structural_vwap_15m", "structural_vwap_slope_15m"]:
        frame[name] = [1.] * 6 + [-1.] * 6
    frame.loc[frame.index[3], "price_action_strength"] = 4
    frame.loc[frame.index[7], "structural_trend_5m"] = 1.
    policy = ConfidencePolicy(.6, .7, .7, .2, 3, confirmation_bars=2, direction_source="price_action",
                              minimum_price_strength=.75, maximum_price_strength=3.,
                              require_structural_alignment=True, block_chop_windows=True, require_setup_event=True)
    move, call = np.full(12, .9), np.r_[np.full(6, .9), np.full(6, .1)]
    positions, sessions = np.arange(12), np.zeros(12)
    scalar = independent_decisions(move, call, positions, sessions, asdict(policy), frame)
    vector = confidence_decisions(move, call, positions, sessions, policy, context=frame)
    np.testing.assert_array_equal(scalar, vector)
    assert (scalar != 2).sum() == 3
    for end in range(1, len(frame)):
        np.testing.assert_array_equal(scalar[:end], independent_decisions(
            move[:end], call[:end], positions[:end], sessions[:end], asdict(policy), frame.iloc[:end]))


def test_setup_acceptance_does_not_weaken_structural_precision_or_support():
    metrics = {"strict_directional_precision": .55, "resolved_directional_precision": .8,
               "resolved_signal_count": 30, "signal_counts": {"CALL": 10, "PUT": 10}}
    stage1 = {"balanced_accuracy": .51}
    accepted = independent_acceptance(metrics, stage1, "setup_sniper")
    assert all(accepted.values())
    assert accepted == independent_acceptance(metrics, stage1, "structural_sniper")
    for key, value in [("strict_directional_precision", .5499), ("resolved_directional_precision", .7999),
                       ("resolved_signal_count", 29), ("signal_counts", {"CALL": 9, "PUT": 10})]:
        assert not all(independent_acceptance({**metrics, key: value}, stage1, "setup_sniper").values())
    assert not all(independent_acceptance(metrics, {"balanced_accuracy": .5}, "setup_sniper").values())
