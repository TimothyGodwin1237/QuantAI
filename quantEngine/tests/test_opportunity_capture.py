import numpy as np
import pandas as pd
import pytest

from entry_ai.raw_events.opportunities import (
    OpportunityConfig, build_opportunity_events, daily_signal_metrics, opportunity_capture_report,
)


def candles(closes, start="2024-01-02T03:45Z", sessions=None):
    frame = pd.DataFrame({"timestamp": pd.date_range(start, periods=len(closes), freq="min"),
                          "close": np.asarray(closes, float), "atr_pct": .0001})
    return frame, pd.Series(np.zeros(len(frame), dtype=int) if sessions is None else sessions)


SMALL = OpportunityConfig(horizon=4, minimum_move=.01, atr_multiple=3, signal_lookback=2)


def test_first_close_direction_atr_at_anchor_and_whole_horizon_nonoverlap():
    frame, sessions = candles([100, 102, 98, 103, 104, 104, 106, 108, 109, 110])
    events = build_opportunity_events(frame, sessions, np.arange(len(frame)), SMALL)
    assert events.anchor_position.tolist() == [0, 5]
    assert events.direction.tolist() == [0, 0]
    assert events.hit_position.tolist() == [1, 6]
    assert events.end_position.tolist() == [4, 9]
    changed = frame.copy()
    changed.loc[1:4, "atr_pct"] = 10
    assert build_opportunity_events(changed, sessions, np.arange(len(frame)), SMALL).iloc[0].to_dict() == events.iloc[0].to_dict()
    assert events.iloc[0].decision_as_of == "2024-01-02T03:46:00+00:00"


def test_signal_after_anchor_is_only_late_detection_and_wrong_side_never_captures():
    frame, sessions = candles([100, 100, 100, 102, 103])
    pos = np.arange(len(frame))
    later = opportunity_capture_report(frame, sessions, pos, [2, 0, 2, 2, 2], SMALL)
    assert later["captured"] == 0 and later["late_detections_among_missed"] == 1
    assert later["events"][0]["late_signal_delay_minutes"] == 1
    assert later["detected_before_first_hit"] == 1 and later["captured_with_room"] == 1
    wrong = opportunity_capture_report(frame, sessions, pos, [1, 2, 2, 2, 2], SMALL)
    assert wrong["captured"] == 0
    assert wrong["detected_before_first_hit"] == 0 and wrong["captured_with_room"] == 0
    assert wrong["events"][0]["miss_reason"] == "OPPOSITE_RECENT_SIGNAL"
    right = opportunity_capture_report(frame, sessions, pos, [0, 2, 2, 2, 2], SMALL)
    assert right["captured"] == 1 and right["events"][0]["signal_lead_minutes"] == 0


def test_recent_signal_credit_and_latest_opposite_signal_supersedes_earlier_match():
    frame, sessions = candles([100, 100, 100, 100, 100, 102, 104])
    pos = np.arange(len(frame))
    events = build_opportunity_events(frame, sessions, np.array([2]), SMALL, exposure_positions=pos)
    assert events.anchor_position.tolist() == [2]
    result = opportunity_capture_report(frame, sessions, pos, [0, 2, 2, 2, 2, 2, 2], SMALL, events=events)
    assert result["captured"] == 1 and result["events"][0]["signal_lead_minutes"] == 2
    result = opportunity_capture_report(frame, sessions, pos, [0, 1, 2, 2, 2, 2, 2], SMALL, events=events)
    assert result["captured"] == 0 and result["events"][0]["latest_recent_signal_direction"] == 1


@pytest.mark.parametrize("kind", ["gap", "session", "invalid_close", "unobserved_bar"])
def test_incomplete_or_invalid_future_window_has_no_opportunity(kind):
    frame, sessions = candles([100, 100, 102, 103, 104])
    exposure = np.arange(5)
    if kind == "gap":frame.loc[2:, "timestamp"] += pd.Timedelta(minutes=1)
    if kind == "session":sessions.iloc[2:] = 1
    if kind == "invalid_close":frame.loc[3, "close"] = np.nan
    if kind == "unobserved_bar":exposure = np.array([0, 1, 3, 4])
    events = build_opportunity_events(frame, sessions, np.array([0]), SMALL, exposure_positions=exposure)
    assert events.empty


def test_no_signal_credit_across_gap_or_session_even_for_adjacent_row_positions():
    frame, sessions = candles([100, 100, 100, 102, 103, 104])
    frame.loc[1:, "timestamp"] += pd.Timedelta(minutes=20)
    pos = np.arange(len(frame))
    events = build_opportunity_events(frame, sessions, np.array([1]), SMALL, exposure_positions=pos)
    result = opportunity_capture_report(frame, sessions, pos, [0, 2, 2, 2, 2, 2], SMALL, events=events)
    assert result["captured"] == 0
    assert result["detected_before_first_hit"] == 0 and result["captured_with_room"] == 0


@pytest.mark.parametrize("side,closes", [(0, [100, 100.5, 100.8, 101.5, 102]),
                                        (1, [100, 99.5, 99.2, 98.5, 98])])
def test_detection_and_half_target_room_are_distinct_symmetric_diagnostics(side, closes):
    frame, sessions = candles(closes)
    pos = np.arange(len(frame))
    half = opportunity_capture_report(frame, sessions, pos, [2, side, 2, 2, 2], SMALL)
    assert half["captured"] == 0
    assert half["detected_before_first_hit"] == 1 and half["captured_with_room"] == 1
    assert half["events"][0]["remaining_target_fraction"] == pytest.approx(.5)
    assert half["events"][0]["room_capture_latency_minutes"] == 1
    assert half["mean_detection_latency_minutes"] == 1
    near_target = opportunity_capture_report(frame, sessions, pos, [2, 2, side, 2, 2], SMALL)
    assert near_target["detected_before_first_hit"] == 1 and near_target["captured_with_room"] == 0
    at_target = opportunity_capture_report(frame, sessions, pos, [2, 2, 2, side, 2], SMALL)
    assert at_target["detected_before_first_hit"] == 1 and at_target["captured_with_room"] == 0
    assert at_target["detection_includes_first_hit_close"] is True
    after_target = opportunity_capture_report(frame, sessions, pos, [2, 2, 2, 2, side], SMALL)
    assert after_target["detected_before_first_hit"] == 0 and after_target["captured_with_room"] == 0


def test_latest_opposite_only_supersedes_credit_inside_each_matching_window():
    frame, sessions = candles([100, 100, 100.5, 102, 103])
    pos = np.arange(len(frame))
    superseded = opportunity_capture_report(frame, sessions, pos, [0, 2, 1, 2, 2], SMALL)
    assert superseded["captured"] == 1  # An opposite after anchor cannot change past anticipation.
    assert superseded["detected_before_first_hit"] == 0 and superseded["captured_with_room"] == 0
    after_hit = opportunity_capture_report(frame, sessions, pos, [0, 2, 2, 2, 1], SMALL)
    assert after_hit["detected_before_first_hit"] == 1 and after_hit["captured_with_room"] == 1
    restarted = opportunity_capture_report(frame, sessions, pos, [0, 1, 0, 2, 2], SMALL)
    assert restarted["detected_before_first_hit"] == 1 and restarted["captured_with_room"] == 1
    assert restarted["events"][0]["detection_signal_position"] == 2
    assert restarted["events"][0]["room_capture_signal_position"] == 2
    too_late = opportunity_capture_report(frame, sessions, pos, [0, 1, 2, 0, 2], SMALL)
    assert too_late["detected_before_first_hit"] == 1 and too_late["captured_with_room"] == 0


def test_zero_signal_trading_days_are_in_daily_denominator():
    first, _ = candles([100] * 5)
    second, _ = candles([100] * 5, start="2024-01-03T03:45Z")
    frame = pd.concat([first, second], ignore_index=True)
    sessions = pd.Series([0] * 5 + [1] * 5)
    metrics = daily_signal_metrics(frame, sessions, np.array([0, 1]), [0, 1], exposure_positions=np.arange(10))
    assert metrics["trading_days"] == 2 and metrics["average_signals_per_day"] == 1
    assert metrics["zero_signal_days"] == 1 and metrics["days_with_1_to_2_signals"] == 1
    assert metrics["fraction_days_with_a_signal"] == .5


def test_empty_opportunities_have_undefined_capture_rate_and_explicit_zero_days():
    frame, sessions = candles([100] * 10)
    result = opportunity_capture_report(frame, sessions, [], [], SMALL, exposure_positions=np.arange(10))
    assert result["opportunity_count"] == 0 and result["capture_rate"] is None
    assert result["daily_frequency"]["zero_signal_days"] == 1


def test_invalid_positions_labels_and_cached_configuration_fail_closed():
    frame, sessions = candles([100, 102, 103, 104, 105])
    for pos in ([1, 0], [0, 0], [-1], [5], [0.5]):
        with pytest.raises(ValueError):build_opportunity_events(frame, sessions, pos, SMALL)
    with pytest.raises(ValueError):opportunity_capture_report(frame, sessions, [0], [3], SMALL)
    events = build_opportunity_events(frame, sessions, [0], SMALL)
    with pytest.raises(ValueError, match="configuration"):
        opportunity_capture_report(frame, sessions, [0], [0], OpportunityConfig(), events=events)


def test_future_perturbations_change_event_outcomes_but_do_not_change_supplied_signals():
    frame, sessions = candles([100, 100, 100, 102, 103])
    pos = np.arange(5);signals = np.array([0, 2, 2, 2, 2]);before = signals.copy()
    first = opportunity_capture_report(frame, sessions, pos, signals, SMALL)
    frame.loc[1:, "close"] = [100, 100, 98, 97]
    second = opportunity_capture_report(frame, sessions, pos, signals, SMALL)
    assert first["captured"] == 1 and second["captured"] == 0
    np.testing.assert_array_equal(signals, before)
