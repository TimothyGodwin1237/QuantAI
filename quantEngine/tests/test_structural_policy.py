from dataclasses import asdict

import numpy as np
import pytest

from entry_ai.decision.classification_policy import (
    ConfidencePolicy, confidence_decisions, select_confidence_policy, structural_selection_key,
)
from entry_ai.evaluation.classification import acceptance, classification_metrics


def aligned_context(sides, minutes=None):
    sides = np.asarray(sides)
    signed = np.where(sides == 0, 1., -1.)
    return {"price_action_side": sides, "price_action_strength": np.ones(len(sides)),
            "structural_trend_15m": signed.copy(), "structural_vwap_15m": signed.copy(),
            "structural_vwap_slope_15m": signed.copy(),
            "session_minute": np.full(len(sides), 60) if minutes is None else np.asarray(minutes)}


def sniper_policy():
    return ConfidencePolicy(.55, .65, .65, .25, 20, direction_source="price_action",
                            require_structural_alignment=True, block_chop_windows=True)


def test_structural_veto_blocks_each_conflicting_regime_and_unknown_context():
    context = aligned_context([0, 1, 0, 0, 1, 1])
    context["structural_trend_15m"][2] = -1
    context["structural_vwap_15m"][3] = -1
    context["structural_vwap_slope_15m"][4] = 1
    context["structural_trend_15m"][5] = np.nan
    decisions, reasons = confidence_decisions([.9] * 6, [.9, .1, .9, .9, .1, .1],
        np.arange(6), np.arange(6), sniper_policy(), context=context, return_reasons=True)
    np.testing.assert_array_equal(decisions, [0, 1, 2, 2, 2, 2])
    assert list(reasons[2:5]) == ["STRUCTURAL_15M_DIRECTION_VETO"] * 3
    assert reasons[5] == "STRUCTURAL_CONTEXT_UNAVAILABLE"
    del context["structural_trend_15m"]
    with pytest.raises(ValueError, match="Structural"):
        confidence_decisions([.9] * 6, [.9] * 6, np.arange(6), np.arange(6), sniper_policy(), context=context)


def test_session_windows_use_emission_time_and_include_both_edges_correctly():
    # Candle starts11:13,11:14,13:28,13:29,15:13,15:14 respectively.
    context = aligned_context([0] * 6, [118, 119, 253, 254, 358, 359])
    decisions, reasons = confidence_decisions([.9] * 6, [.9] * 6, np.arange(6), np.arange(6),
        sniper_policy(), context=context, return_reasons=True)
    np.testing.assert_array_equal(decisions, [0, 2, 2, 0, 0, 2])
    assert list(reasons[[1, 2, 5]]) == ["SESSION_WINDOW_BLOCKED"] * 3


def test_structural_policy_prefix_invariance_and_global_cooldown():
    sides = np.array([0, 1, 0, 1, 0, 1])
    positions = np.array([0, 1, 10, 20, 21, 40])
    scores = np.where(sides == 0, .9, .1)
    context = aligned_context(sides)
    expected = confidence_decisions([.9] * 6, scores, positions, [0] * 6, sniper_policy(), context=context)
    np.testing.assert_array_equal(expected, [0, 2, 2, 1, 2, 1])
    for end in range(1, 7):
        actual = confidence_decisions([.9] * end, scores[:end], positions[:end], [0] * end,
            sniper_policy(), context={key: value[:end] for key, value in context.items()})
        np.testing.assert_array_equal(actual, expected[:end])


def test_tail_search_accepts_supported_sparse_signals_and_preserves_timeout_denominator():
    size = 300
    sides = np.arange(size) % 2
    labels = np.full(size, 2)
    labels[:40] = sides[:40]
    context = aligned_context(sides)
    move = np.r_[np.full(50, .9), np.full(size - 50, .1)]
    call = np.where(sides == 0, .9, .1)
    selected = select_confidence_policy(labels, move, call, np.arange(size), np.arange(size), 20,
                                        profile="structural_sniper", context=context)
    metrics = selected["metrics"]
    assert selected["accepted"]
    assert metrics["signal_count"] == 50
    assert metrics["strict_directional_precision"] == .8
    assert metrics["resolved_directional_precision"] == 1.
    assert metrics["no_trade_label_signal_count"] == 10
    assert selected["search"]["daily_minimum"] is None
    assert selected["search"]["quantiles"]["call"] == [.95, .97, .99]
    assert all(acceptance(metrics, {"balanced_accuracy": .6}, "structural_sniper").values())
    tiny = classification_metrics([0, 1], [0, 1])
    assert structural_selection_key(metrics) > structural_selection_key(tiny)
    assert not all(acceptance(tiny, {"balanced_accuracy": .6}, "structural_sniper").values())


def test_legacy_policy_defaults_do_not_activate_new_vetoes():
    policy = ConfidencePolicy(.55, .65, .65, .25, 1)
    np.testing.assert_array_equal(confidence_decisions([.9, .9], [.9, .1], [0, 1], [0, 0], policy), [0, 1])
    assert asdict(policy)["require_structural_alignment"] is False
