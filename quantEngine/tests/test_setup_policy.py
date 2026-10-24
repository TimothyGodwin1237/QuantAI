from dataclasses import replace

import numpy as np
import pytest

from entry_ai.decision.classification_policy import ConfidencePolicy, confidence_decisions, select_confidence_policy
from entry_ai.decision.setup_events import setup_event_mask
from entry_ai.evaluation.classification import classification_metrics


def setup_context(sides):
    sides = np.asarray(sides)
    sign = np.where(sides == 0, 1., -1.)
    return {
        "price_action_side": sides, "price_action_strength": np.ones(len(sides)),
        "structural_trend_5m": sign.copy(), "structural_trend_15m": sign.copy(),
        "structural_vwap_15m": sign.copy(), "structural_vwap_slope_15m": sign.copy(),
        "session_minute": np.full(len(sides), 60),
        "vwap_atr": sign.copy(), "candle_streak_signed": sign.copy(),
    }


def policy(**kwargs):
    return replace(ConfidencePolicy(.55, .65, .65, .25, 20, direction_source="price_action",
                                    require_structural_alignment=True, block_chop_windows=True,
                                    require_setup_event=True), **kwargs)


def test_setup_policy_has_mandatory_5m_veto_and_exhaustion_cap():
    context = setup_context([0, 1, 0, 1, 0])
    context["structural_trend_5m"][2] = -1
    context["price_action_strength"][3] = 4
    context["session_minute"][4] = 120
    decisions, reasons = confidence_decisions([.9] * 5, [.9, .1, .9, .1, .9], np.arange(5), np.arange(5),
        policy(maximum_price_strength=3), context=context, return_reasons=True)
    np.testing.assert_array_equal(decisions, [0, 1, 2, 2, 2])
    assert list(reasons[2:]) == ["NOT_STRUCTURAL_SETUP"] * 3
    with pytest.raises(ValueError, match="price-action"):
        policy(direction_source="model")
    with pytest.raises(ValueError, match="boolean"):
        policy(require_setup_event=1)


def test_compressed_setup_search_preserves_confirmations_cooldown_and_prefixes():
    positions = np.array([0, 1, 2, 3, 10, 11, 12, 13, 30, 31])
    sides = np.array([0, 0, 1, 1, 1, 1, 1, 1, 0, 0])
    context = setup_context(sides)
    context["price_action_strength"][[2, 6]] = .2
    scores = np.where(sides == 0, .9, .1)
    current = policy(confirmation_bars=2)
    setup = setup_event_mask(context)
    full = confidence_decisions(np.full(10, .9), scores, positions, [0] * 10, current, context=context)
    subset = confidence_decisions(np.full(setup.sum(), .9), scores[setup], positions[setup],
        np.zeros(setup.sum()), current, context={key: value[setup] for key, value in context.items()})
    expanded = np.full(10, 2)
    expanded[setup] = subset
    np.testing.assert_array_equal(expanded, full)
    np.testing.assert_array_equal(full, [2, 0, 2, 2, 2, 2, 2, 2, 2, 0])
    for end in range(1, 11):
        prefix = confidence_decisions(np.full(end, .9), scores[:end], positions[:end], [0] * end,
            current, context={key: value[:end] for key, value in context.items()})
        np.testing.assert_array_equal(prefix, full[:end])


def test_setup_tail_search_uses_only_setup_scores_but_all_outcomes_for_metrics():
    count = 200
    sides = np.arange(count) % 2
    context = setup_context(sides)
    context["structural_trend_5m"][100:] *= -1
    move = np.r_[np.full(50, .9), np.full(50, .2), np.full(100, .99)]
    call = np.where(sides == 0, .9, .1)
    labels = np.full(count, 2)
    labels[:40] = sides[:40]
    labels[80:100] = -1  # Unknown outcomes must not alter the quantile population.
    selected = select_confidence_policy(labels, move, call, np.arange(count), np.arange(count), 20,
                                        profile="setup_sniper", context=context)
    assert selected["accepted"]
    assert selected["search"]["quantile_population_count"] == 100
    assert selected["search"]["threshold_grids"]["move"] == [.55, .9]
    assert selected["policy"]["require_setup_event"]
    assert selected["search"]["confirmation_grid"] == [1, 2]
    chosen = ConfidencePolicy(**selected["policy"])
    full = confidence_decisions(move, call, np.arange(count), np.arange(count), chosen, context=context)
    known = labels >= 0
    assert selected["metrics"] == classification_metrics(labels[known], full[known], np.arange(count)[known])
    assert selected["metrics"]["signal_count"] == 50
    assert selected["metrics"]["strict_directional_precision"] == .8
    assert selected["metrics"]["resolved_directional_precision"] == 1
    # Flipping labels can alter policy ranking, but cannot affect cutoff provenance.
    alternate = select_confidence_policy(np.where(labels < 0, labels, 2), move, call, np.arange(count),
        np.arange(count), 20, profile="setup_sniper", context=context)
    assert not alternate["accepted"]
    assert alternate["search"]["threshold_grids"] == selected["search"]["threshold_grids"]
