"""Independent auditing of high-confidence structural decisions and support."""
from dataclasses import asdict

import numpy as np
import pytest

from entry_ai.decision.classification_policy import ConfidencePolicy, confidence_decisions
from entry_ai.evaluation.classification import acceptance, classification_metrics
from entry_ai.verify_classification_run import independent_acceptance, independent_decisions


def structural_policy(**overrides):
    return ConfidencePolicy(**{
        "move_threshold": .65, "call_threshold": .7, "put_threshold": .7,
        "minimum_direction_margin": .4, "cooldown_bars": 12,
        "direction_source": "price_action", "minimum_price_strength": 1.,
        "require_structural_alignment": True, "block_chop_windows": True, **overrides,
    })


def context(sides, minutes):
    sign = np.where(np.asarray(sides) == 0, 1., -1.)
    return {"price_action_side": sides, "price_action_strength": np.ones(len(sides)),
            "structural_trend_15m": sign.copy(), "structural_vwap_15m": sign.copy(),
            "structural_vwap_slope_15m": sign.copy(), "session_minute": minutes}


def replay(data, policy=None, sessions=None):
    policy = policy or structural_policy()
    sides = np.asarray(data["price_action_side"])
    n = len(sides)
    args = (np.full(n, .9), np.where(sides == 0, .9, .1), np.arange(n),
            np.arange(n) if sessions is None else sessions)
    actual = independent_decisions(*args, asdict(policy), data)
    np.testing.assert_array_equal(actual, confidence_decisions(*args, policy, context=data))
    return actual


def test_structural_veto_blocks_countertrend_neutral_and_missing_values():
    data = context([0, 1, 0, 1, 0, 1], [60] * 6)
    data["structural_trend_15m"][2] = -1
    data["structural_vwap_15m"][3] = 1
    data["structural_vwap_slope_15m"][4] = 0
    data["structural_vwap_slope_15m"][5] = np.nan
    np.testing.assert_array_equal(replay(data), [0, 1, 2, 2, 2, 2])


def test_session_window_veto_uses_actionable_close_time_and_exact_boundaries():
    # Open times: 09:14, 09:15, 11:13, 11:14, 13:28, 13:29, 15:13, 15:14 IST.
    data = context([0, 1, 0, 1, 0, 1, 0, 1], [-1, 0, 118, 119, 253, 254, 358, 359])
    np.testing.assert_array_equal(replay(data), [2, 1, 0, 2, 2, 1, 0, 2])


def test_structural_veto_does_not_update_cooldown_and_is_prefix_causal():
    data = context([0, 0, 1, 1, 0, 0], [60] * 6)
    data["structural_vwap_15m"][0] = -1
    policy = structural_policy(cooldown_bars=3)
    expected = replay(data, policy, np.zeros(6))
    np.testing.assert_array_equal(expected, [2, 0, 2, 2, 0, 2])
    for stop in range(1, 7):
        np.testing.assert_array_equal(replay({key: value[:stop] for key, value in data.items()},
                                            policy, np.zeros(stop)), expected[:stop])


def test_missing_structural_context_is_not_silently_accepted():
    data = context([0], [60])
    del data["structural_trend_15m"]
    with pytest.raises(ValueError):
        replay(data)


def test_structural_acceptance_needs_strict_resolved_and_nontrivial_support():
    predictions = np.repeat([0, 1], 30)
    # 40 correct, 10 opposite, 10 timeout: resolved=.8, strict=2/3.
    labels = np.r_[np.zeros(20), np.ones(5), np.full(5, 2),
                   np.ones(20), np.zeros(5), np.full(5, 2)]
    metrics = classification_metrics(labels, predictions)
    gates = independent_acceptance(metrics, {"balanced_accuracy": .51}, "structural_sniper")
    assert gates == acceptance(metrics, {"balanced_accuracy": .51}, "structural_sniper")
    assert all(gates.values())
    # Even 100% resolved precision cannot hide many NO_TRADE false positives.
    timeout_heavy = classification_metrics(np.r_[np.zeros(15), np.ones(15), np.full(50, 2)],
                                           np.r_[np.zeros(15), np.ones(65)])
    failed = independent_acceptance(timeout_heavy, {"balanced_accuracy": .51}, "structural_sniper")
    assert failed["resolved_directional_precision_at_least_80_percent"]
    assert not failed["strict_precision_at_least_55_percent"]
    tiny = classification_metrics(np.array([0, 1]), np.array([0, 1]))
    failed = independent_acceptance(tiny, {"balanced_accuracy": .51}, "structural_sniper")
    assert failed["resolved_directional_precision_at_least_80_percent"]
    assert not failed["at_least_30_resolved_signals"]
    assert not failed["at_least_10_call_signals"]
    assert not failed["at_least_10_put_signals"]
