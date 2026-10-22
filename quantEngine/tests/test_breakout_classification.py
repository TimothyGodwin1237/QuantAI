from dataclasses import asdict

import numpy as np
import pandas as pd
import pytest

from entry_ai.decision.classification_policy import ConfidencePolicy, confidence_decisions, coverage_ok
from entry_ai.evaluation.classification import classification_metrics
from entry_ai.features.classification import MODEL_INPUT_FEATURES
from entry_ai.labeling.breakout import BreakoutConfig, label_breakouts
from entry_ai.training.classifiers import EntryClassifiers
from entry_ai.verify_classification_run import independent_decisions, independent_labels, independent_metrics, assert_same


def label_fixture():
    rng = np.random.default_rng(33)
    close = 20000 + np.concatenate([np.arange(80) * 5, 400 - np.arange(80) * 6, rng.normal(0, 3, 80)])
    frame = pd.DataFrame({
        "timestamp": pd.date_range("2025-01-02T03:45Z", periods=len(close), freq="min"),
        "close": close, "high": close + 1, "low": close - 1, "atr_pct": .0002,
    })
    return frame, pd.Series(np.zeros(len(frame), dtype=int))


def test_breakout_supervision_matches_independent_path_and_is_not_intrabar_execution():
    frame, sessions = label_fixture()
    config = BreakoutConfig(horizon=10, lookback=10, minimum_move=.001, atr_multiple=3, minimum_efficiency=.35)
    result = label_breakouts(frame, sessions, config)
    expected = independent_labels(frame, sessions, np.arange(len(frame)), config)
    np.testing.assert_array_equal(result["label"], expected)
    assert result["label"][20] == 0 and result["label"][100] == 1
    assert not result["valid"][-10:].any()
    # Wicks inside the future window must never act as simulated price barriers.
    changed = frame.copy()
    changed.loc[25, "high"] = 40000
    changed.loc[25, "low"] = 10000
    assert label_breakouts(changed, sessions, config)["label"][20] == result["label"][20]
    changed = frame.copy()
    changed.loc[31:, "close"] *= .5
    assert label_breakouts(changed, sessions, config)["label"][20] == result["label"][20]


def test_labels_are_price_scale_invariant_and_reject_gapped_windows():
    frame, sessions = label_fixture()
    expected = label_breakouts(frame, sessions)
    scaled = frame.copy()
    scaled[["close", "high", "low"]] *= 4
    np.testing.assert_array_equal(expected["label"], label_breakouts(scaled, sessions)["label"])
    gapped = frame.drop(index=30)
    result = label_breakouts(gapped, sessions.drop(index=30))
    assert not result["valid"][20]


def test_policy_uses_only_confidence_and_global_cooldown_and_margin():
    move = np.full(10, .9)
    call = np.array([.7, .2, .7, .56, .8, .2, .2, .7, .8, .7])
    pos = np.arange(10)
    sessions = np.array([0] * 6 + [1] * 4)
    policy = ConfidencePolicy(.7, .65, .65, cooldown_bars=3)
    result = confidence_decisions(move, call, pos, sessions, policy)
    np.testing.assert_array_equal(result, [0, 2, 2, 2, 0, 2, 1, 2, 2, 0])
    np.testing.assert_array_equal(result, independent_decisions(move, call, pos, sessions, asdict(policy)))
    with pytest.raises(ValueError):
        ConfidencePolicy(.6, .6, .6, minimum_direction_margin=0)
    with pytest.raises(ValueError):
        confidence_decisions(move, call, pos[::-1], sessions, policy)


def test_coverage_uses_50_to_100_annualized_signals_on_observed_sessions():
    for count in [50, 75, 100]:
        assert coverage_ok({"annualized_signal_count": count})
    for count in [None, 0, 49.99, 100.01]:
        assert not coverage_ok({"annualized_signal_count": count})
    labels = np.full(84, 2)
    decisions = np.r_[np.zeros(25), np.full(59, 2)]
    metrics = classification_metrics(labels, decisions, np.arange(84))
    assert metrics["annualized_signal_count"] == 75


def test_strict_precision_counts_no_trade_false_positives():
    y = np.array([0, 1, 2, 2, 0])
    decisions = np.array([0, 0, 0, 1, 2])
    metrics = classification_metrics(y, decisions)
    assert metrics["strict_directional_precision"] == .25
    assert metrics["resolved_directional_precision"] == .5
    assert_same(metrics, independent_metrics(y, decisions))


def test_stage2_excludes_no_trade_and_uses_exact_balanced_weights(monkeypatch):
    import entry_ai.training.classifiers as module
    calls = []

    class CapturingClassifier:
        def __init__(self, **params):
            self.params = params

        def fit(self, X, y, sample_weight):
            calls.append((X, y, sample_weight, self.params))

    monkeypatch.setattr(module.xgb, "XGBClassifier", CapturingClassifier)
    X = pd.DataFrame(np.ones((9, len(MODEL_INPUT_FEATURES))), columns=MODEL_INPUT_FEATURES)
    labels = np.array([0, 0, 1, 2, 2, 2, 2, 2, 2])
    models = EntryClassifiers().fit(X, labels)
    assert len(calls) == 2
    assert calls[0][0].shape[0] == 9 and calls[1][0].shape[0] == 3
    np.testing.assert_array_equal(calls[1][1], [1, 1, 0])
    np.testing.assert_allclose(calls[1][2], [.75, .75, 1.5])
    assert all(c[3]["objective"] == "binary:logistic" for c in calls)
    assert models.training_rows == {"stage1": 9, "stage2": 3}
    assert not {"hour_of_day", "time_sin", "atr_14", "close"} & set(calls[1][0].columns)


def test_only_two_classifiers_survive_save_load_roundtrip(tmp_path):
    rng = np.random.default_rng(7)
    X = pd.DataFrame(rng.normal(size=(300, len(MODEL_INPUT_FEATURES))), columns=MODEL_INPUT_FEATURES)
    labels = np.tile([0, 1, 2], 100)
    model = EntryClassifiers().fit(X, labels, max_depth=2, n_estimators=3)
    model.save(tmp_path)
    loaded = EntryClassifiers.load(tmp_path)
    for a, b in zip(model.predict_scores(X), loaded.predict_scores(X)):
        np.testing.assert_array_equal(a, b)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["metadata.json", "stage1_move.json", "stage2_direction.json"]


def test_chronological_partition_purges_entire_supervision_horizon():
    from entry_ai.train import partition_positions
    from entry_ai.config.training_config import TrainingConfig
    frame = pd.DataFrame(np.ones((300, len(MODEL_INPUT_FEATURES))), columns=MODEL_INPUT_FEATURES)
    frame["timestamp"] = pd.date_range("2025-01-02T03:45Z", periods=len(frame), freq="min")
    sessions = pd.Series(np.zeros(len(frame), dtype=int))
    config = TrainingConfig(
        labels=BreakoutConfig(),
        train_end=str(frame.timestamp[99]), validation_start=str(frame.timestamp[105]),
        validation_end=str(frame.timestamp[199]), test_start=str(frame.timestamp[205]),
    )
    positions = partition_positions(frame, sessions, config)
    assert positions["train"][-1] == 84
    assert positions["validation"][-1] == 184
    assert positions["test"][-1] == 279
    assert positions["train"][-1] + 20 < positions["validation"][0]


def test_validation_buffers_prioritize_supported_policies():
    from entry_ai.decision.classification_policy import validation_buffer_ok, selection_key
    def metrics(n, resolved, precision):
        return {"signal_count": n, "signal_counts": {"CALL": n // 2, "PUT": n - n // 2},
                "resolved_signal_count": resolved, "resolved_directional_precision": precision,
                "annualized_signal_count": n, "strict_directional_precision": precision * resolved / n, "accuracy": .85}
    buffered = metrics(75, 20, .8)
    assert validation_buffer_ok(buffered)
    assert not validation_buffer_ok(metrics(49, 20, .9))
    assert not validation_buffer_ok(metrics(75, 9, .9))
    assert selection_key(buffered) > selection_key(metrics(101, 20, .95))
    assert selection_key(buffered) > selection_key(metrics(75, 9, .95))
    assert selection_key(buffered) > selection_key(metrics(75, 20, .79))


def test_sniper_acceptance_and_independent_boundary_agreement():
    from entry_ai.evaluation.classification import acceptance
    from entry_ai.verify_classification_run import independent_acceptance
    metric = {"signal_count": 75, "signal_counts": {"CALL": 25, "PUT": 50},
              "annualized_signal_count": 75, "resolved_signal_count": 10, "resolved_directional_precision": .80,
              "strict_directional_precision": .105, "accuracy": .80}
    expected = {
        "overall_accuracy_at_least_80_percent": True,
        "stage1_balanced_accuracy_above_chance": True,
        "resolved_directional_precision_at_least_80_percent": True,
        "at_least_10_resolved_signals": True,
        "annualized_signal_count_between_50_and_100": True,
    }
    assert acceptance(metric, {"balanced_accuracy": .51}) == expected
    assert independent_acceptance(metric, {"balanced_accuracy": .51}) == expected
    metric["resolved_directional_precision"] = .799
    assert not acceptance(metric, {"balanced_accuracy": .51})["resolved_directional_precision_at_least_80_percent"]
    assert not independent_acceptance(metric, {"balanced_accuracy": .51})["resolved_directional_precision_at_least_80_percent"]
    metric["resolved_signal_count"] = 9
    assert not acceptance(metric, {"balanced_accuracy": .51})["at_least_10_resolved_signals"]


@pytest.mark.parametrize("correct, accepted", [(60, True), (59, False), (0, False)])
def test_search_never_accepts_sub_80_percent_resolved_precision(correct, accepted):
    from entry_ai.decision.classification_policy import select_confidence_policy
    labels = np.r_[np.zeros(correct), np.ones(75 - correct), np.full(177, 2)].astype(int)
    move = np.r_[np.full(75, .99), np.full(177, .1)]
    call = np.r_[np.full(75, .99), np.full(177, .5)]
    selected = select_confidence_policy(labels, move, call, np.arange(252), np.arange(252), 20)
    assert selected["accepted"] is accepted
    assert selected["search"]["diagnostic_only"] is not accepted
    assert selected["policy"]["minimum_direction_margin"] >= .4
    assert selected["policy"]["call_threshold"] >= .7
    assert selected["policy"]["put_threshold"] >= .7
    if not accepted:
        assert selected["search"]["accepted_candidates"] == 0
