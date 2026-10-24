import numpy as np
import pytest

from entry_ai.decision.classification_policy import (
    ConfidencePolicy, confidence_decisions, precision_selection_key, select_confidence_policy,
)
from entry_ai.evaluation.classification import classification_metrics


def test_precision_search_accepts_supported_sparse_signals_without_a_daily_quota():
    size = 200
    labels = np.full(size, 2)
    labels[:60] = np.arange(60) % 2
    move = np.where(labels != 2, .9, .1)
    call = np.where(labels == 0, .9, .1)
    direction = np.where(labels == 0, 1., -1.)
    context = {"price_action_side": labels, "price_action_strength": np.ones(size),
               "ema_3_vs_8": direction, "return_3m": direction * .01}
    selected = select_confidence_policy(labels, move, call, np.arange(size), np.arange(size), 12,
                                         profile="precision_first", context=context)
    assert selected["accepted"]
    assert selected["metrics"]["signal_count"] == 60
    assert selected["metrics"]["annualized_signal_count"] / 252 == .3
    assert selected["search"]["target_signals_per_session"] is None
    assert selected["policy"]["move_threshold"] >= .55
    assert min(selected["policy"]["call_threshold"], selected["policy"]["put_threshold"]) >= .6


def test_precision_rank_prefers_reliable_accuracy_over_more_correct_captures():
    def metrics(per_side, correct):
        predicted = np.repeat([0, 1], per_side)
        observed = np.r_[np.zeros(correct), np.full(per_side-correct, 2),
                         np.ones(correct), np.full(per_side-correct, 2)]
        return classification_metrics(observed, predicted)
    # Busier candidate has more correct signals, but more than 2 in 10 fail.
    assert precision_selection_key(metrics(40, 36)) > precision_selection_key(metrics(100, 75))
    # 1/1 for each direction cannot beat supported accuracy.
    assert precision_selection_key(metrics(40, 36)) > precision_selection_key(metrics(1, 1))


def test_weak_example_scores_are_rejected_in_both_directions():
    policy = ConfidencePolicy(.55, .6, .6, .2, 20, 3, 1, "price_action", .75, 3., True)
    context = {"price_action_side": [1, 0], "price_action_strength": [1., 1.],
               "ema_3_vs_8": [-1., 1.], "return_3m": [-.01, .01]}
    result = confidence_decisions([.3723, .3723], [.4472, .5528], [0, 1], [0, 1], policy, context=context)
    np.testing.assert_array_equal(result, [2, 2])


def test_precision_reasons_identify_countertrend_and_already_extended_entries():
    policy = ConfidencePolicy(.55, .6, .6, .2, 20, 3, 1, "price_action", .75, 3., True)
    context = {"price_action_side": [0, 1, 0], "price_action_strength": [4., 1., 1.],
               "ema_3_vs_8": [1., 1., 1.], "return_3m": [.01, -.01, .01]}
    result, reasons = confidence_decisions([.9]*3, [.8, .2, .8], [0, 1, 2], [0, 1, 2], policy,
                                           context=context, return_reasons=True)
    np.testing.assert_array_equal(result, [2, 2, 0])
    assert list(reasons) == ["PRICE_MOVEMENT_OVEREXTENDED", "TREND_DIRECTION_CONFLICT", "PRICE_ACTION_SIGNAL"]
    del context["return_3m"]
    with pytest.raises(ValueError, match="Trend"):
        confidence_decisions([.9]*3, [.8, .2, .8], [0, 1, 2], [0, 1, 2], policy, context=context)
