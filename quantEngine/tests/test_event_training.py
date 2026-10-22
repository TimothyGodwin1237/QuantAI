"""Behavioral coverage for setup-conditioned model training and evaluation."""
from dataclasses import asdict

import numpy as np
import pandas as pd

from entry_ai.config.training_config import TrainingConfig
from entry_ai.decision.classification_policy import ConfidencePolicy, confidence_decisions
from entry_ai.features.classification import MODEL_INPUT_FEATURES
from entry_ai.train import evaluate, partition_positions, validation_timeline
from entry_ai.training.classifiers import EntryClassifiers
from entry_ai.verify_classification_run import (
    assert_same, independent_binary, independent_decisions, independent_metrics,
)


def setup_fixture():
    frame = pd.DataFrame(np.ones((9, len(MODEL_INPUT_FEATURES))), columns=MODEL_INPUT_FEATURES,
                         index=np.arange(9) * 7 + 3)
    frame["timestamp"] = pd.date_range("2026-01-05T04:00Z", periods=9, freq="min")
    frame["price_action_side"] = [0, 2, 1, 2, 0, 1, 2, 0, 1]
    frame["price_action_strength"] = 2.
    labels = np.array([0, 1, 1, 0, 2, 0, 2, 2, 1])
    return frame, labels


def test_non_setup_labels_cannot_change_fitted_targets_or_balanced_weights(monkeypatch):
    import entry_ai.training.classifiers as module
    fitted = []

    class CapturingClassifier:
        def __init__(self, **parameters):
            pass

        def fit(self, frame, labels, sample_weight):
            fitted.append((frame.copy(), labels.copy(), sample_weight.copy()))

    monkeypatch.setattr(module.xgb, "XGBClassifier", CapturingClassifier)
    frame, labels = setup_fixture()
    model = EntryClassifiers().fit(frame, labels)
    assert model.trigger_conditioned
    assert model.training_rows == {"stage1": 6, "stage2": 4}
    assert model.class_counts == {"stage1": [2, 4], "stage2": [2, 2]}
    assert fitted[0][0].index.tolist() == frame.index[[0, 2, 4, 5, 7, 8]].tolist()
    assert fitted[1][0].index.tolist() == frame.index[[0, 2, 5, 8]].tolist()
    np.testing.assert_array_equal(fitted[0][1], [1, 1, 0, 1, 0, 1])
    np.testing.assert_array_equal(fitted[1][1], [1, 0, 1, 0])
    np.testing.assert_allclose(fitted[0][2], [.75, .75, 1.5, .75, 1.5, .75])

    changed = labels.copy()
    changed[frame.price_action_side.to_numpy() == 2] = [2, 1, 0]
    EntryClassifiers().fit(frame, changed)
    for first, second in zip(fitted[:2], fitted[2:]):
        pd.testing.assert_frame_equal(first[0], second[0])
        np.testing.assert_array_equal(first[1], second[1])
        np.testing.assert_array_equal(first[2], second[2])


def test_evaluation_conditions_classifiers_but_keeps_all_rows_in_policy_metrics():
    frame, labels = setup_fixture()
    move = np.array([.9, .9, .9, .9, .2, .8, .1, .8, .9])
    call = np.array([.8, .1, .2, .8, .7, .2, .5, .7, .2])

    class Model:
        trigger_conditioned = True

        def predict_scores(self, selected):
            assert selected.index.equals(frame.index)
            return move, call

    positions = np.arange(len(frame))
    sessions = pd.Series(np.zeros(len(frame)), index=frame.index)
    policy = ConfidencePolicy(.4, .5, .5, .1, 1, 1, 1, "price_action", .75)
    metrics, predictions = evaluate(Model(), frame, labels, positions, sessions, policy)
    setups = np.array([True, False, True, False, True, True, False, True, True])
    direction = setups & (labels != 2)
    expected = independent_decisions(move, call, positions, sessions, asdict(policy), context=frame)
    assert metrics["policy"]["rows"] == 9
    assert metrics["stage1"]["rows"] == 6
    assert metrics["stage2"]["rows"] == 4
    assert_same(metrics["stage1"], independent_binary((labels[setups] != 2).astype(int), move[setups], ["NO_TRADE", "MOVE"]))
    assert_same(metrics["stage2"], independent_binary((labels[direction] == 0).astype(int), call[direction], ["PUT", "CALL"]))
    assert_same(metrics["policy"], independent_metrics(labels, expected, frame.timestamp.dt.date))
    np.testing.assert_array_equal(predictions.prediction, expected)


def test_training_start_excludes_older_fit_rows_while_preserving_historical_context():
    frame = pd.DataFrame(np.ones((300, len(MODEL_INPUT_FEATURES))), columns=MODEL_INPUT_FEATURES)
    frame["timestamp"] = pd.date_range("2026-01-05T03:45Z", periods=len(frame), freq="min")
    sessions = pd.Series(np.zeros(len(frame)))
    config = TrainingConfig(train_start=str(frame.timestamp[50]), train_end=str(frame.timestamp[100]),
                            validation_start=str(frame.timestamp[101]), validation_end=str(frame.timestamp[200]),
                            test_start=str(frame.timestamp[201]))
    partitions = partition_positions(frame, sessions, config)
    assert partitions["train"][0] == 50
    assert partitions["train"][-1] + config.labels.horizon < 101
    assert partitions["validation"][-1] + config.labels.horizon < 201
    assert partitions["test"][-1] == len(frame) - config.labels.horizon - 1


def test_hybrid_policy_is_prefix_causal_with_gaps_confirmations_and_session_resets():
    rng = np.random.default_rng(746)
    size = 400
    move = rng.uniform(.2, 1., size)
    call = rng.uniform(.05, .95, size)
    positions = np.cumsum(rng.choice([1, 1, 1, 2], size=size))
    sessions = np.repeat(np.arange(4), size // 4)
    context = {"price_action_side": rng.choice([0, 1, 2], size=size),
               "price_action_strength": rng.uniform(0, 3, size)}
    policy = ConfidencePolicy(.4, .5, .5, .1, 12, 2, 2, "price_action", .75)
    full = confidence_decisions(move, call, positions, sessions, policy, context=context)
    independent = independent_decisions(move, call, positions, sessions, asdict(policy), context=context)
    np.testing.assert_array_equal(full, independent)
    assert np.count_nonzero(full != 2) > 0
    for stop in [20, 99, 100, 101, 201, 399]:
        prefix = confidence_decisions(move[:stop], call[:stop], positions[:stop], sessions[:stop], policy,
                                      context={key: values[:stop] for key, values in context.items()})
        np.testing.assert_array_equal(full[:stop], prefix)


def test_unlabeled_candles_still_change_cooldown_before_scored_outcomes():
    frame = pd.DataFrame({"timestamp": pd.date_range("2026-01-05T04:00Z", periods=8, freq="min"),
                          "x": [1., 1., 1., 1., np.nan, 1., 1., 1.],
                          "move": [.1, .9, .9, .9, .9, .9, .9, .9],
                          "call": [.8, .8, .8, .2, .2, .2, .8, .8]})
    sessions = pd.Series(np.zeros(len(frame)))
    known_positions = np.array([0, 2, 5, 6, 7])
    labels = np.array([2, 0, 1, 0, 2])
    policy = ConfidencePolicy(.5, .6, .6, .1, 6, 2)

    class Model:
        trigger_conditioned = False
        model_input_features = ["x"]

        def predict_scores(self, selected):
            assert selected.index.tolist() == [0, 1, 2, 3, 5, 6, 7]
            return selected.move.to_numpy(), selected.call.to_numpy()

    metrics, saved = evaluate(Model(), frame, labels, known_positions, sessions, policy)
    # Unscored CALL at 1 suppresses 2; unscored PUT at 3 suppresses 5.
    np.testing.assert_array_equal(saved.prediction, [2, 2, 2, 0, 2])
    assert metrics["policy"]["signal_count"] == 1
    finite_positions = np.flatnonzero(np.isfinite(frame.x))
    expected = independent_decisions(frame.move.iloc[finite_positions].to_numpy(),
        frame.call.iloc[finite_positions].to_numpy(), finite_positions,
        sessions.iloc[finite_positions], asdict(policy))
    np.testing.assert_array_equal(saved.prediction, expected[np.searchsorted(finite_positions, known_positions)])


def test_validation_timeline_keeps_unknown_rows_without_importing_their_outcomes():
    frame = pd.DataFrame(np.ones((15, len(MODEL_INPUT_FEATURES))), columns=MODEL_INPUT_FEATURES)
    frame["timestamp"] = pd.date_range("2026-01-05T04:00Z", periods=len(frame), freq="min")
    frame.loc[8, MODEL_INPUT_FEATURES[0]] = np.nan
    known_positions, labels = np.array([5, 9, 11]), np.array([0, 2, 1])
    config = TrainingConfig(validation_start=str(frame.timestamp[4]), validation_end=str(frame.timestamp[12]))
    positions, padded = validation_timeline(frame, known_positions, labels, config)
    np.testing.assert_array_equal(positions, [4, 5, 6, 7, 9, 10, 11, 12])
    np.testing.assert_array_equal(padded, [-1, 0, -1, -1, 2, -1, 1, -1])


def test_hybrid_policy_and_independent_verifier_both_enforce_direction_margin():
    policy = ConfidencePolicy(.4, .5, .5, .4, 1, 1, 1, "price_action", .75)
    context = {"price_action_side": [0, 0, 1, 1], "price_action_strength": [2.] * 4}
    move, call, positions, sessions = np.full(4, .9), np.array([.6, .8, .4, .2]), np.arange(4), np.zeros(4)
    actual = confidence_decisions(move, call, positions, sessions, policy, context=context)
    np.testing.assert_array_equal(actual, [2, 0, 2, 1])
    np.testing.assert_array_equal(actual, independent_decisions(move, call, positions, sessions, asdict(policy), context))
