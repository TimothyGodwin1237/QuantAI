"""Independent precision gates and observable setup filters."""
import numpy as np
import pytest

from entry_ai.decision.classification_policy import ConfidencePolicy, confidence_decisions
from entry_ai.evaluation.classification import acceptance, classification_metrics
from entry_ai.verify_classification_run import independent_acceptance, independent_decisions


def test_precision_acceptance_counts_timeouts_and_checks_each_direction():
    predictions = np.repeat([0, 1], 50)
    outcomes = np.r_[np.repeat(0, 40), np.repeat(2, 10), np.repeat(1, 40), np.repeat(2, 10)]
    metrics = classification_metrics(outcomes, predictions, np.arange(100))
    gates = independent_acceptance(metrics, {"balanced_accuracy": .51}, "precision_first")
    assert gates == acceptance(metrics, {"balanced_accuracy": .51}, "precision_first")
    assert all(gates.values())  # .8 strict with one signal/day remains acceptable.
    assert not any("session" in key or "annual" in key for key in gates)
    outcomes[0] = 2
    failed = independent_acceptance(classification_metrics(outcomes, predictions),
                                    {"balanced_accuracy": .51}, "precision_first")
    assert failed["resolved_directional_precision_at_least_80_percent"]
    assert not failed["strict_precision_at_least_80_percent"]
    assert not failed["call_precision_at_least_80_percent"]
    assert failed["put_precision_at_least_80_percent"]


def test_precision_acceptance_rejects_tiny_perfect_samples_and_weak_puts():
    perfect = classification_metrics(np.r_[np.zeros(50), np.ones(29)], np.r_[np.zeros(50), np.ones(29)])
    gates = independent_acceptance(perfect, {"balanced_accuracy": .6}, "precision_first")
    assert gates["strict_precision_at_least_80_percent"]
    assert gates["at_least_30_call_signals"] and not gates["at_least_30_put_signals"]
    predictions = np.r_[np.zeros(100), np.ones(40)]
    outcomes = np.r_[np.zeros(100), np.ones(20), np.zeros(20)]
    gates = independent_acceptance(classification_metrics(outcomes, predictions),
                                   {"balanced_accuracy": .6}, "precision_first")
    assert gates["strict_precision_at_least_80_percent"]
    assert not gates["put_precision_at_least_80_percent"]


def strict_policy():
    return {"move_threshold": .55, "call_threshold": .6, "put_threshold": .6,
            "minimum_direction_margin": .2, "cooldown_bars": 20, "reversal_cooldown_bars": 3,
            "confirmation_bars": 1, "direction_source": "price_action",
            "minimum_price_strength": .75, "maximum_price_strength": 3., "require_trend_alignment": True}


def test_independent_setup_filter_requires_directional_trend_without_exhaustion():
    context = {"price_action_side": [0, 1, 0, 1, 0, 1, 0],
               "price_action_strength": [1., 3., 3.01, 1., 1., 1., .75],
               "ema_3_vs_8": [1., -1., 1., 1., 0., -1., 1.],
               "return_3m": [.01, -.01, .01, -.01, .01, .01, .01]}
    actual = independent_decisions([.9] * 7, [.8, .2, .8, .2, .8, .2, .8],
                                   np.arange(7), np.arange(7), strict_policy(), context)
    np.testing.assert_array_equal(actual, [0, 1, 2, 2, 2, 2, 0])
    main = confidence_decisions([.9] * 7, [.8, .2, .8, .2, .8, .2, .8], np.arange(7), np.arange(7),
                                ConfidencePolicy(**strict_policy()), context=context)
    np.testing.assert_array_equal(actual, main)
    # Inputs at a later candle cannot change already emitted decisions.
    for end in range(1, 8):
        subset = {key: value[:end] for key, value in context.items()}
        prefix = independent_decisions([.9] * end, [.8, .2, .8, .2, .8, .2, .8][:end],
                                       np.arange(end), np.arange(end), strict_policy(), subset)
        np.testing.assert_array_equal(prefix, actual[:end])


@pytest.mark.parametrize("bad", [{}, {"ema_3_vs_8": [float("nan")], "return_3m": [.01]},
                                  {"ema_3_vs_8": [1., 1.], "return_3m": [.01]}])
def test_independent_trend_filter_rejects_missing_nonfinite_or_unaligned_context(bad):
    context = {"price_action_side": [0], "price_action_strength": [1.], **bad}
    with pytest.raises(ValueError, match="Trend"):
        independent_decisions([.1], [.5], [0], [0], strict_policy(), context)
