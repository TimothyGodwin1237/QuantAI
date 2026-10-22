from dataclasses import asdict

import numpy as np
import pandas as pd

from entry_ai.decision.classification_policy import ConfidencePolicy, confidence_decisions, select_confidence_policy
from entry_ai.evaluation.classification import acceptance
from entry_ai.labeling.breakout import BreakoutConfig, label_breakouts
from entry_ai.verify_classification_run import independent_labels, independent_decisions, independent_acceptance


def test_first_passage_retains_a_short_move_that_reverses_before_horizon_close():
    prices = [100, 100, 100, 102, 103, 101, 99, 98, 100, 100]
    frame = pd.DataFrame({"timestamp": pd.date_range("2026-01-02T04:00Z", periods=10, freq="min"),
                          "close": prices, "high": np.array(prices) + .1,
                          "low": np.array(prices) - .1, "atr_pct": .001})
    sessions = pd.Series(np.zeros(10))
    config = BreakoutConfig(horizon=6, lookback=2, minimum_move=.015, atr_multiple=1, outcome="first_passage")
    actual = label_breakouts(frame, sessions, config)["label"]
    np.testing.assert_array_equal(actual, independent_labels(frame, sessions, np.arange(10), config))
    assert actual[1] == 0  # up first, even though the terminal close is down
    assert actual[3] == 1  # the short rally can be followed by a distinct reversal
    wick = frame.copy()
    wick.loc[2, "low"] = 1  # no assumed ordering or fills from future wicks
    assert label_breakouts(wick, sessions, config)["label"][1] == 0
    missing = frame.drop(index=4)
    assert label_breakouts(missing, sessions.drop(index=4), config)["label"][1] == -1


def test_opposite_direction_can_fire_before_same_direction_cooldown_finishes():
    policy = ConfidencePolicy(.5, .6, .6, .1, 12, 2, 2)
    calls = np.array([.8, .8, .8, .2, .2, .2, .8, .2, .2])
    moves = np.full(9, .9)
    positions, sessions = np.arange(9), np.zeros(9)
    decisions, reasons = confidence_decisions(moves, calls, positions, sessions, policy, return_reasons=True)
    np.testing.assert_array_equal(decisions, [2, 0, 2, 2, 1, 2, 2, 2, 2])
    assert reasons[2] == "SAME_DIRECTION_COOLDOWN"
    assert reasons[4] == "REVERSAL_SIGNAL"
    np.testing.assert_array_equal(decisions, independent_decisions(moves, calls, positions, sessions, asdict(policy)))
    for end in range(1, 10):
        np.testing.assert_array_equal(decisions[:end], confidence_decisions(moves[:end], calls[:end],
                                                                          positions[:end], sessions[:end], policy))


def test_confirmation_needs_adjacent_observations_and_does_not_bridge_sessions():
    policy = ConfidencePolicy(.5, .6, .6, .1, 8, 2, 2)
    decisions = confidence_decisions([.9]*4, [.8]*4, [0, 2, 3, 4], [0, 0, 1, 1], policy)
    np.testing.assert_array_equal(decisions, [2, 2, 2, 0])


def test_active_policy_targets_daily_coverage_both_directions_and_counts_timeouts():
    n = 40 * 30
    days = np.repeat(np.arange(40), 30)
    positions = np.arange(n)
    chosen = np.flatnonzero(np.tile(np.isin(np.arange(30), [2, 11, 20]), 40))
    labels = np.full(n, 2)
    labels[chosen] = np.arange(len(chosen)) % 2
    move, call = np.full(n, .1), np.full(n, .5)
    move[chosen] = .99
    call[chosen] = np.where(labels[chosen] == 0, .99, .01)
    context = {"price_action_side": labels, "price_action_strength": np.full(n, 3.)}
    selected = select_confidence_policy(labels, move, call, positions, days, 12, profile="active_moves", context=context)
    assert 2 <= selected["metrics"]["annualized_signal_count"] / 252 <= 3
    assert min(selected["metrics"]["signal_counts"].values()) > 0
    assert selected["accepted"]
    assert selected["policy"]["reversal_cooldown_bars"] == 2
    metrics = selected["metrics"]
    assert acceptance(metrics, {"balanced_accuracy": .6}, "active_moves") == independent_acceptance(
        metrics, {"balanced_accuracy": .6}, "active_moves")
    metrics = {**metrics, "strict_directional_precision": .1}
    assert not all(acceptance(metrics, {"balanced_accuracy": .6}, "active_moves").values())


def test_replay_reporting_never_uses_future_label_availability_to_emit_signals():
    from entry_ai.evaluation.replay_audit import replay_audit
    class Model:
        model_input_features = ["x"]
        def predict_scores(self, frame):
            return np.full(len(frame), .9), np.array([.8, .8, .2, .2])
    frame = pd.DataFrame({"timestamp": pd.date_range("2026-07-09T04:00Z", periods=4, freq="min"),
                          "close": [100., 101., 102., 101.], "x": 1.})
    predictions, report = replay_audit(Model(), frame, pd.Series([0]*4), np.array([0, 2, -1, 1]),
        ConfidencePolicy(.5, .6, .6, .1, 1, 1), "2026-07-01T00:00Z")
    assert predictions.prediction.tolist() == [0, 0, 1, 1]
    july = report["monthly"]["2026-07"]
    assert july["signals"] == 4 and july["signals_without_complete_outcome"] == 1
    assert july["evaluated"]["signal_count"] == 3
    assert july["evaluated"]["strict_directional_precision"] == 2 / 3


def test_price_action_can_confirm_put_without_relabeling_model_call_score():
    policy = ConfidencePolicy(.4, .3, .3, .1, 12, 2, 1, "price_action", .75)
    context = {"price_action_side": [0, 2, 1], "price_action_strength": [2., 0., 1.]}
    move, call, positions, sessions = [.6]*3, [.58]*3, [0, 1, 2], [0]*3
    result = confidence_decisions(move, call, positions, sessions, policy, context=context)
    np.testing.assert_array_equal(result, [0, 2, 1])
    np.testing.assert_array_equal(result, independent_decisions(move, call, positions, sessions, asdict(policy), context))
    rejected = confidence_decisions(move, [.58, .58, .9], positions, sessions, policy, context=context)
    assert rejected[-1] == 2  # strong contrary learned confidence vetoes the PUT


def test_price_action_context_is_prefix_causal_and_does_not_bridge_missing_minutes():
    from entry_ai.features.feature_generator import build_causal_features
    from test_trading_calendar import market_candles
    frame = market_candles(["2025-01-24", "2025-01-27", "2025-01-28"])
    expected = build_causal_features(frame)
    columns = ["price_action_side", "price_action_strength"]
    prefix = build_causal_features(frame.iloc[:270])
    pd.testing.assert_frame_equal(prefix[columns], expected.iloc[:270][columns])
    changed = frame.copy()
    changed.loc[270:, ["open", "high", "low", "close"]] *= 2
    pd.testing.assert_frame_equal(build_causal_features(changed).iloc[:270][columns], prefix[columns])
    missing = build_causal_features(frame.drop(index=150))
    assert missing.loc[151, "price_action_side"] == 2


def test_accepted_active_policy_cannot_be_displaced_by_more_captures_below_precision_gate(monkeypatch):
    import entry_ai.decision.classification_policy as policy_module
    # Both candidates meet frequency/support requirements. The second captures
    # more correct directions but fails the user's 80% resolved-precision gate.
    accepted = {"signal_count": 200, "signal_counts": {"CALL": 100, "PUT": 100},
                "annualized_signal_count": 630., "strict_directional_precision": .6,
                "resolved_directional_precision": .8, "resolved_signal_count": 150}
    diagnostic = {"signal_count": 240, "signal_counts": {"CALL": 120, "PUT": 120},
                  "annualized_signal_count": 756., "strict_directional_precision": .6,
                  "resolved_directional_precision": .72, "resolved_signal_count": 200}
    candidates = iter([accepted])
    monkeypatch.setattr(policy_module, "classification_metrics", lambda *args: next(candidates, diagnostic))
    selected = select_confidence_policy(np.array([0, 1, 2]), np.array([.9]*3), np.array([.9, .1, .5]),
        np.arange(3), np.zeros(3), 12, profile="active_moves",
        context={"price_action_side": [0, 1, 2], "price_action_strength": [3., 3., 0.]})
    assert selected["accepted"]
    assert selected["metrics"] == accepted
    assert selected["search"]["accepted_candidates"] == 1
