"""Causal episodes, full-session exposure and non-invasive policy tracing."""
from dataclasses import asdict

import numpy as np
import pandas as pd
import pytest

from entry_ai.decision.classification_policy import ConfidencePolicy, confidence_decisions
from entry_ai.decision.setup_events import setup_event_mask
from entry_ai.evaluation.actionable import actionable_metrics, deduplicate_actionable_events, regular_session_mask
from entry_ai.verify_classification_run import independent_decisions, independent_setup_mask


def minute_times(size=60):
    return pd.date_range("2024-01-02T04:00Z", periods=size, freq="min")


def context(size=8):
    return {"price_action_side": np.zeros(size), "price_action_strength": np.full(size, 2.),
        "structural_trend_5m": np.ones(size), "structural_trend_15m": np.ones(size),
        "structural_vwap_15m": np.ones(size), "structural_vwap_slope_15m": np.ones(size),
        "session_minute": np.arange(size) + 15., "vwap_atr": np.ones(size),
        "candle_streak_signed": np.ones(size)}


def setup_policy(**overrides):
    values = dict(move_threshold=.55, call_threshold=.6, put_threshold=.6,
        minimum_direction_margin=.1, cooldown_bars=4, confirmation_bars=2,
        direction_source="price_action", minimum_price_strength=.75,
        maximum_price_strength=5., require_structural_alignment=True, block_chop_windows=True,
        require_setup_event=True, max_extension_from_vwap_atr=6., max_consecutive_bars=6)
    return ConfidencePolicy(**(values | overrides))


def test_regular_session_is_open_timestamp_exclusive_at_close_and_excludes_muhurat():
    times = pd.to_datetime(["2024-01-02T03:44Z", "2024-01-02T03:45Z", "2024-01-02T09:59Z",
                            "2024-01-02T10:00Z", "2024-01-03T03:45Z"])
    np.testing.assert_array_equal(regular_session_mask(times, [False, False, False, False, True]),
                                  [False, True, True, False, False])
    with pytest.raises(ValueError, match="Muhurat"):
        regular_session_mask(times, [False, False, None, False, False])


def test_global_episode_suppresses_both_directions_until_horizon_and_is_prefix_causal():
    times = minute_times(50)
    pred = np.full(50, 2)
    pred[[0, 1, 12, 23, 24, 25, 47, 48]] = [0, 0, 1, 1, 1, 0, 0, 0]
    actual, detail = deduplicate_actionable_events(times, pred, horizon_bars=24)
    np.testing.assert_array_equal(np.flatnonzero(actual != 2), [0, 24, 48])
    np.testing.assert_array_equal(actual[actual != 2], [0, 1, 0])
    np.testing.assert_array_equal(np.flatnonzero(detail["overlap_mask"]), [1, 12, 23, 25, 47])
    assert detail["episode_id"][12] == 0
    assert detail["episode_id"][25] == 1
    assert detail["events"][0]["decision_as_of"] == "2024-01-02T04:01:00+00:00"
    assert detail["events"][0]["episode_end_as_of"] == "2024-01-02T04:25:00+00:00"
    for end in [1, 12, 23, 24, 25, 49]:
        prefix, _ = deduplicate_actionable_events(times[:end], pred[:end], horizon_bars=24)
        np.testing.assert_array_equal(actual[:end], prefix)


def test_episode_resets_at_actual_gap_or_new_date_not_at_no_trade_bar():
    times = pd.to_datetime(["2024-01-02T04:00Z", "2024-01-02T04:01Z", "2024-01-02T04:02Z",
                            "2024-01-02T04:04Z", "2024-01-03T04:00Z"])
    actual, _ = deduplicate_actionable_events(times, [0, 2, 1, 1, 0], horizon_bars=24)
    np.testing.assert_array_equal(actual, [0, 2, 2, 1, 0])


def test_full_exposure_retains_zero_day_partial_day_and_distinguishes_three_counts():
    day1 = pd.date_range("2024-01-02T03:45Z", periods=375, freq="min")
    day2 = pd.date_range("2024-01-03T03:45Z", periods=375, freq="min")
    day3 = pd.date_range("2024-01-04T04:00Z", periods=5, freq="min")
    exposure = day1.append(day2).append(day3)
    timeline = day1[15:65].append(day3)
    pred = np.full(len(timeline), 2)
    pred[[0, 1, 24, 48]] = [0, 1, 1, 0]
    raw = np.full(len(timeline), 2)
    raw[:50] = 0
    m = actionable_metrics(timeline, pred, horizon_bars=24, raw_qualified_decisions=raw,
                           exposure_timestamps=exposure)
    assert m["observed_regular_sessions"] == 3
    assert m["complete_regular_sessions"] == 2
    assert m["partial_regular_sessions"] == 1
    assert m["raw_qualified_prediction_bars"] == 50
    assert m["post_policy_prediction_bars"] == 4
    assert m["actionable_event_count"] == 3
    assert m["overlap_suppressed_prediction_bars"] == 1
    assert m["mean_events_per_session"] == 1.
    assert m["median_events_per_session"] == 0.
    assert m["session_categories"] == {"zero": 2, "one": 0, "two_to_three": 1, "more_than_three": 0}
    assert m["session_percentages"]["zero"] == pytest.approx(200/3)
    assert m["daily"][2]["missing_regular_minutes"] == 370
    assert m["actionable_signal_counts"] == {"CALL": 2, "PUT": 1}
    assert not m["average_two_to_three_objective_met"]


def test_average_objective_never_requires_two_events_each_day():
    days = [pd.date_range(f"2024-01-0{day}T03:45Z", periods=121, freq="min") for day in (2, 3)]
    times = days[0].append(days[1])
    pred = np.full(len(times), 2)
    pred[np.arange(0, 121, 24)] = 0
    m = actionable_metrics(times, pred, horizon_bars=24)
    assert m["mean_events_per_session"] == 3
    assert m["session_categories"]["zero"] == 1
    assert m["session_categories"]["more_than_three"] == 1
    assert m["average_two_to_three_objective_met"]
    assert m["raw_qualified_prediction_bars"] is None


def test_exposure_and_muhurat_flags_fail_closed_and_empty_result_is_defined():
    empty = actionable_metrics([], [], horizon_bars=24)
    assert empty["observed_regular_sessions"] == 0
    assert empty["mean_events_per_session"] is None
    assert not empty["average_two_to_three_objective_met"]
    with pytest.raises(ValueError, match="exposure"):
        actionable_metrics(minute_times(2), [0, 1], horizon_bars=24, exposure_timestamps=minute_times(1))
    with pytest.raises(ValueError, match="disagree"):
        actionable_metrics(minute_times(2), [0, 1], horizon_bars=24,
                           is_muhurat=[True, False], exposure_timestamps=minute_times(2))
    for horizon in (0, True, 1.5):
        with pytest.raises(ValueError):
            deduplicate_actionable_events(minute_times(2), [0, 1], horizon_bars=horizon)
    with pytest.raises(ValueError, match="one-minute"):
        regular_session_mask(["2024-01-02T04:00:01Z"])


def test_setup_components_use_exact_same_mask_and_preserve_overlapping_failures():
    ctx = context()
    ctx["structural_trend_5m"][1] = -1
    ctx["session_minute"][1] = 130
    ctx["vwap_atr"][1] = 7
    ctx["price_action_strength"][2] = .2
    ctx["structural_vwap_15m"][3] = np.nan
    rule = dict(minimum_strength=.75, maximum_strength=5., max_extension_from_vwap_atr=6., max_consecutive_bars=6)
    actual, components = setup_event_mask(ctx, **rule, return_components=True)
    np.testing.assert_array_equal(actual, setup_event_mask(ctx, **rule))
    np.testing.assert_array_equal(actual, independent_setup_mask(ctx, rule))
    np.testing.assert_array_equal(actual, np.logical_and.reduce(list(components.values())))
    assert not components["structural_trend_5m"][1]
    assert not components["session_window"][1]
    assert not components["vwap_atr_within_bound"][1]
    # Mutating a returned diagnostic must not alias another mask or its result.
    expected = actual.copy()
    components["finite_context"][:] = False
    np.testing.assert_array_equal(actual, expected)


def test_trace_keeps_default_decisions_reasons_and_independent_replay_identical():
    ctx = context(8)
    move, call = np.full(8, .9), np.full(8, .8)
    policy = setup_policy()
    pos, sessions = np.arange(8), np.zeros(8)
    expected, reasons = confidence_decisions(move, call, pos, sessions, policy, return_reasons=True, context=ctx)
    actual, traced_reasons, trace = confidence_decisions(move, call, pos, sessions, policy, context=ctx, return_trace=True)
    np.testing.assert_array_equal(actual, expected)
    np.testing.assert_array_equal(reasons, traced_reasons)
    np.testing.assert_array_equal(actual, independent_decisions(move, call, pos, sessions, asdict(policy), ctx))
    np.testing.assert_array_equal(actual, [2, 0, 2, 2, 2, 0, 2, 2])
    np.testing.assert_array_equal(trace["raw_qualified_decisions"], np.zeros(8))
    assert trace["confirmation"]["passed"].sum() == 7
    assert trace["cooldown"]["eligible"].sum() == 7
    assert trace["cooldown"]["passed"].sum() == 2
    assert trace["ordered_funnel"][-1]["remaining"] == 2
    assert sum(stage["removed"] for stage in trace["ordered_funnel"]) == 6


def test_trace_retains_model_and_setup_vetoes_that_single_reason_overwrites():
    ctx = context()
    ctx["structural_trend_5m"][2] = -1
    ctx["session_minute"][2] = 130
    move, call = np.full(8, .9), np.full(8, .8)
    move[2] = .1
    call[2] = .5
    _, reasons, trace = confidence_decisions(move, call, np.arange(8), np.zeros(8), setup_policy(), context=ctx, return_trace=True)
    assert reasons[2] == "NOT_STRUCTURAL_SETUP"
    masks = trace["gate_masks"]
    for name in ("stage1_move", "direction_margin", "direction_confidence", "setup.structural_trend_5m", "session_window"):
        assert not masks[name][2]
    assert not trace["confirmation"]["eligible"][2]
    assert not trace["cooldown"]["eligible"][2]


@pytest.mark.parametrize("source", ["model", "price_action"])
def test_trace_prefix_parity_on_gaps_sessions_side_changes_and_confirmation(source):
    rng = np.random.default_rng(294)
    n = 100
    ctx = context(n)
    sides = rng.integers(0, 2, n)
    ctx["price_action_side"] = sides
    ctx["session_minute"] = np.arange(n) % 60 + 15
    for key in ("structural_trend_5m", "structural_trend_15m", "structural_vwap_15m", "structural_vwap_slope_15m"):
        ctx[key] = np.where(sides == 0, 1., -1.)
    policy = setup_policy(direction_source=source, require_setup_event=source=="price_action",
        max_extension_from_vwap_atr=6. if source=="price_action" else None,
        max_consecutive_bars=6 if source=="price_action" else None)
    move, call = rng.uniform(.4, 1, n), rng.uniform(.1, .9, n)
    pos = np.arange(n) + (np.arange(n) > 43)
    sessions = np.arange(n) // 50
    full, reasons, trace = confidence_decisions(move, call, pos, sessions, policy, context=ctx, return_trace=True)
    np.testing.assert_array_equal(full, independent_decisions(move, call, pos, sessions, asdict(policy), ctx))
    for end in (20, 44, 50, 51, 99):
        sub = {key:value[:end] for key,value in ctx.items()}
        result, why, detail = confidence_decisions(move[:end], call[:end], pos[:end], sessions[:end], policy, context=sub, return_trace=True)
        np.testing.assert_array_equal(result, full[:end])
        np.testing.assert_array_equal(why, reasons[:end])
        np.testing.assert_array_equal(detail["raw_qualified_decisions"], trace["raw_qualified_decisions"][:end])
