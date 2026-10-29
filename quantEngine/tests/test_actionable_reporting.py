"""Research accounting cannot use missing labels to change prediction state."""
import numpy as np
import pandas as pd
import pytest

from entry_ai.decision.classification_policy import ConfidencePolicy
from entry_ai.raw_events.reporting import evaluate, aggregate_predictions


def data(n=70):
    frame = pd.DataFrame({"timestamp": pd.date_range("2024-01-02T04:00Z", periods=n, freq="min"),
                          "close": np.full(n, 100.), "atr_pct": np.full(n, .0005)})
    return frame, np.zeros(n, dtype=int), np.arange(n), np.full(n, 2, dtype=int)


def run(frame, sessions, positions, labels, sides, move=None, call=None, **extra):
    size = len(positions)
    context = {"price_action_side": sides, "price_action_strength": np.full(size, 2.), **extra}
    policy = ConfidencePolicy(.5, .6, .6, .1, 1, direction_source="price_action")
    return evaluate(frame, sessions, positions, labels,
        np.full(size, .9) if move is None else move,
        np.where(np.asarray(sides) == 1, .1, .9) if call is None else call,
        policy, context, exposure_positions=positions, native_mask=np.asarray(sides) != 2)


def rising(hit=10, signal=5):
    frame, sessions, positions, labels = data()
    frame.loc[hit:, "close"] = 100.2
    labels[:hit] = 0
    sides = np.full(len(frame), 2)
    sides[signal] = 0
    return frame, sessions, positions, labels, sides


def test_unknown_label_cannot_remove_a_signal_or_release_episode_lock():
    frame, sessions, positions, labels = data()
    labels[0], labels[24], labels[48] = -1, 1, 0
    metrics, pred, trace = run(frame, sessions, positions, labels, np.zeros(len(frame)))
    assert pred.loc[0, "label"] == -1 and pred.loc[0, "actionable_event"] == 0
    assert pred.loc[1, "actionable_event"] == 2
    assert metrics["frequency"]["actionable_event_count"] == 3
    assert metrics["frequency"]["raw_qualified_prediction_bars"] == 70
    assert metrics["unknown_label_actionable_events"] == 1
    assert metrics["actionable"]["signal_count"] == 2
    assert metrics["actionable"]["strict_directional_precision"] == .5
    assert metrics["stage2_native"]["confusion_matrix_order"] == ["PUT", "CALL"]
    assert metrics["stage1_native"]["confusion_matrix_order"] == ["NO_TRADE", "MOVE"]
    assert metrics["actionable"]["confusion_matrix_order"] == ["CALL", "PUT", "NO_TRADE"]
    assert metrics["actionable"]["per_side"]["CALL"]["actual_support"] == 1
    assert len(trace["raw_qualified_decisions"]) == len(positions)


@pytest.mark.parametrize("missing", [1, 69])
def test_omitting_unknown_or_unavailable_middle_or_tail_rows_is_rejected(missing):
    frame, sessions, positions, labels = data()
    positions = np.delete(positions, missing)
    with pytest.raises(ValueError, match="full observable timeline"):
        evaluate(frame, sessions, positions, labels, np.full(len(positions), .9), np.full(len(positions), .9),
            ConfidencePolicy(.5, .6, .6, .1, 1), None,
            exposure_positions=np.arange(len(frame)), native_mask=np.ones(len(positions), dtype=bool))


@pytest.mark.parametrize("hit,signal,captured", [(10, 5, 1), (10, 10, 0), (29, 0, 0), (29, 5, 1)])
def test_opportunity_requires_available_early_signal_and_24_bar_forecast_scope(hit, signal, captured):
    metrics, _, _ = run(*rising(hit, signal))
    report = metrics["opportunities"]
    assert report["opportunity_count"] == 1
    assert report["captured"] == captured
    assert report["missed"] == 1-captured
    assert sum(report["first_failed_gate_counts"].values()) == 1-captured
    if captured:
        assert report["events"][0]["matched_signal_position"] == signal


def test_late_signal_with_insufficient_room_does_not_capture_move():
    frame, sessions, positions, labels, sides = rising(10, 6)
    frame.loc[6:9, "close"] = 100.12
    metrics, _, _ = run(frame, sessions, positions, labels, sides)
    assert metrics["opportunities"]["opportunity_count"] == 1
    assert metrics["opportunities"]["captured"] == 0


def test_overlapping_vetoes_are_visible_but_first_failure_is_unique():
    frame, sessions, positions, labels, sides = rising(10, 5)
    metrics, _, _ = run(frame, sessions, positions, labels, sides,
        move=np.full(len(frame), .4), call=np.full(len(frame), .5))
    report = metrics["opportunities"]
    assert report["first_failed_gate_counts"]["stage1_move"] == 1
    assert report["independent_gate_availability"]["stage1_move"] == 0
    assert report["independent_gate_availability"]["direction_margin"] == 0


def test_missing_option_context_does_not_create_a_gap_and_is_a_separate_diagnostic():
    frame, sessions, positions, labels, sides = rising(10, 5)
    sides[5] = 2
    options = np.ones(len(frame), dtype=bool)
    options[:10] = False
    metrics, pred, trace = run(frame, sessions, positions, labels, sides,
        research_options_available=options)
    assert len(pred) == len(frame)
    assert metrics["opportunities"]["first_failed_gate_counts"]["population.options_available"] == 1
    np.testing.assert_array_equal(trace["gate_masks"]["population.options_available"], options)
    sides[5] = 0
    with pytest.raises(ValueError, match="contradicts qualified"):
        run(frame, sessions, positions, labels, sides, research_options_available=options)


def test_original_causal_direction_survives_population_masking_in_diagnostics():
    frame, sessions, positions, labels, causal = rising(10, 5)
    masked = np.full(len(frame), 2)
    allowed = np.ones(len(frame), dtype=bool)
    allowed[:10] = False
    metrics, pred, _ = run(frame, sessions, positions, labels, masked,
        research_causal_side=causal, research_event_trigger=causal != 2,
        research_setup_allowed=allowed)
    assert pred.loc[5, "candidate_side"] == 0
    assert metrics["opportunities"]["first_failed_gate_counts"]["population.setup_allowed"] == 1
    assert metrics["opportunities"]["independent_gate_availability"]["desired_direction"] == 1


def test_opposite_prediction_during_episode_is_not_an_independent_event():
    frame, sessions, positions, labels, sides = rising(10, 5)
    sides[6] = 1
    metrics, pred, _ = run(frame, sessions, positions, labels, sides)
    assert metrics["frequency"]["post_policy_prediction_bars"] == 2
    assert metrics["frequency"]["actionable_event_count"] == 1
    assert pred.loc[6, "decision"] == 1 and pred.loc[6, "actionable_event"] == 2
    assert metrics["opportunities"]["captured"] == 1


def test_one_signal_cannot_match_two_frozen_opportunities():
    frame, sessions, positions, labels = data(100)
    # Two upward opportunities at 0 and 31, both would match a signal at 26.
    frame.loc[29:34, "close"] = 100.16
    frame.loc[35:, "close"] = 100.33
    labels[:] = 0
    sides = np.full(len(frame), 2)
    sides[26] = 0
    metrics, _, _ = run(frame, sessions, positions, labels, sides)
    matches = [x["matched_signal_position"] for x in metrics["opportunities"]["events"] if x["captured"]]
    assert len(matches) == len(set(matches)) == 1
    assert metrics["opportunities"]["first_failed_gate_counts"]["one_to_one_matching"] == 1


def test_aggregate_saved_predictions_reproduce_counts_and_reject_timestamp_mismatch(tmp_path):
    frame, sessions, positions, labels, sides = rising(10, 5)
    metrics, pred, _ = run(frame, sessions, positions, labels, sides)
    path = tmp_path / "predictions.csv"
    pred.to_csv(path, index=False)
    pooled, rebuilt = aggregate_predictions([path], frame, sessions, exposure_positions=positions)
    assert pooled["actionable"] == metrics["actionable"]
    assert pooled["opportunities"]["captured"] == metrics["opportunities"]["captured"]
    assert pooled["frequency"] == metrics["frequency"]
    np.testing.assert_array_equal(rebuilt.actionable_event, pred.actionable_event)
    pred.loc[0, "timestamp"] += pd.Timedelta(minutes=1)
    with pytest.raises(ValueError, match="timestamps"):
        aggregate_predictions([pred], frame, sessions, exposure_positions=positions)


def test_inspected_2026_and_nonregular_rows_cannot_enter_research_report():
    frame, sessions, positions, labels = data()
    frame.timestamp += pd.Timedelta(days=731)
    with pytest.raises(ValueError, match="2026"):
        run(frame, sessions, positions, labels, np.zeros(len(frame)))
    frame, sessions, positions, labels = data()
    frame.timestamp += pd.Timedelta(hours=6)
    with pytest.raises(ValueError, match="regular-session"):
        run(frame, sessions, positions, labels, np.zeros(len(frame)))
