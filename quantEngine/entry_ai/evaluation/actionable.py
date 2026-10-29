"""Causal forecast-episode counts and observed regular-session exposure.

Prediction timestamps identify one-minute candle opens; information becomes
available one minute later. An emitted direction begins one forecast episode.
Any later direction inside that episode is an overlapping prediction, including
an opposite-side prediction. Session changes and actual data gaps reset state.
No target or future observation participates in event creation.
"""
import numpy as np
import pandas as pd


def _timestamps(values):
    times = pd.DatetimeIndex(pd.to_datetime(values, utc=True))
    if times.hasnans or not times.is_unique or not times.is_monotonic_increasing:
        raise ValueError("Timestamps must be unique, complete and chronological")
    if len(times) and np.any(times.as_unit("ns").asi8 % 60_000_000_000):
        raise ValueError("Expected one-minute candle-open timestamps")
    return times


def _muhurat(values, size):
    if values is None:
        return np.zeros(size, dtype=bool)
    flags = np.asarray(values)
    if flags.shape != (size,) or flags.dtype != bool:
        raise ValueError("Muhurat flags must be aligned, nonmissing booleans")
    return flags


def regular_session_mask(timestamps, is_muhurat=None):
    """Observed 09:15 <= candle open < 15:30 IST, excluding flagged Muhurat.

    This identifies regular-hours rows, not an exchange holiday calendar.
    Closed dates are never invented, and observed Saturday sessions are kept.
    """
    times = _timestamps(timestamps)
    flags = _muhurat(is_muhurat, len(times))
    local = times.tz_convert("Asia/Kolkata")
    minute = local.hour * 60 + local.minute
    return np.asarray((minute >= 555) & (minute < 930)) & ~flags


def _decisions(values, size, name):
    array = np.asarray(values)
    if array.shape != (size,) or not np.isin(array, [0, 1, 2]).all():
        raise ValueError(f"{name} must align and use CALL=0, PUT=1, NO_TRADE=2")
    return array.astype(np.int8)


def deduplicate_actionable_events(timestamps, decisions, *, horizon_bars, is_muhurat=None):
    """Return (event decisions, details) on the entire supplied candle timeline.

    A signal at T locks both directions until T+horizon, with no early release
    based on observed future outcomes. Intervals share no future label bars.
    A missing minute resets the episode because its intervening state is not
    observed. Callers must supply the full observable prediction timeline,
    including candles whose eventual labels are unavailable.
    """
    if isinstance(horizon_bars, bool) or not isinstance(horizon_bars, int) or horizon_bars < 1:
        raise ValueError("horizon_bars must be a positive integer")
    times = _timestamps(timestamps)
    values = _decisions(decisions, len(times), "decisions")
    flags = _muhurat(is_muhurat, len(times))
    eligible = regular_session_mask(times, flags)
    days = times.tz_convert("Asia/Kolkata").strftime("%Y-%m-%d").to_numpy()
    nanos = times.as_unit("ns").asi8
    events = np.full(len(times), 2, dtype=np.int8)
    overlap = np.zeros(len(times), dtype=bool)
    episode_id = np.full(len(times), -1, dtype=np.int64)
    lock_until, active_id, last_side = None, -1, None
    records = []
    for i in range(len(times)):
        reset = (i == 0 or days[i] != days[i-1] or nanos[i] - nanos[i-1] != 60_000_000_000
                 or flags[i] != flags[i-1] or not eligible[i])
        if reset:
            lock_until, active_id, last_side = None, -1, None
        if not eligible[i] or values[i] == 2:
            continue
        if lock_until is not None and nanos[i] < lock_until:
            overlap[i] = True
            episode_id[i] = active_id
            continue
        active_id = len(records)
        last_side = int(values[i])
        events[i] = last_side
        episode_id[i] = active_id
        lock_until = nanos[i] + horizon_bars * 60_000_000_000
        records.append({"event_id": active_id, "position": i, "side": last_side,
            "signal": "CALL" if last_side == 0 else "PUT", "timestamp": times[i].isoformat(),
            "decision_as_of": (times[i] + pd.Timedelta(minutes=1)).isoformat(),
            "episode_end_as_of": (times[i] + pd.Timedelta(minutes=horizon_bars + 1)).isoformat(),
            "trading_date": days[i]})
    return events, {"events": records, "overlap_mask": overlap, "episode_id": episode_id,
        "regular_mask": eligible, "horizon_bars": horizon_bars,
        "deduplication": "Global fixed-horizon forecast episodes; opposite predictions inside an episode overlap too; date/data-gap/Muhurat transitions reset state."}


def actionable_metrics(timestamps, decisions, *, horizon_bars, raw_qualified_decisions=None,
                       exposure_timestamps=None, is_muhurat=None, exposure_is_muhurat=None):
    """Report raw qualified bars, post-policy bars and independent episode starts.

    Supply exposure_timestamps from the whole observed period to retain warmup
    days with zero predictions. Partial sessions remain in exposure and are
    explicitly reported; day completeness never gates contemporaneous signals.
    """
    times = _timestamps(timestamps)
    pred = _decisions(decisions, len(times), "decisions")
    flags = _muhurat(is_muhurat, len(times))
    if exposure_timestamps is None:
        exposure = times
        exposure_flags = flags if exposure_is_muhurat is None else _muhurat(exposure_is_muhurat, len(exposure))
    else:
        exposure = _timestamps(exposure_timestamps)
        exposure_flags = _muhurat(exposure_is_muhurat, len(exposure))
    indices = exposure.get_indexer(times)
    if (indices < 0).any():
        raise ValueError("Every prediction timestamp must be in observed exposure")
    if len(times) and not np.array_equal(exposure_flags[indices], flags):
        raise ValueError("Prediction and exposure Muhurat flags disagree")
    raw = None if raw_qualified_decisions is None else _decisions(raw_qualified_decisions, len(times), "raw_qualified_decisions")
    event_pred, details = deduplicate_actionable_events(times, pred, horizon_bars=horizon_bars, is_muhurat=flags)
    eligible = details["regular_mask"]
    exposure_eligible = regular_session_mask(exposure, exposure_flags)
    dates = times.tz_convert("Asia/Kolkata").strftime("%Y-%m-%d").to_numpy()
    exposure_local = exposure.tz_convert("Asia/Kolkata")
    exposure_dates = exposure_local.strftime("%Y-%m-%d").to_numpy()
    observed_dates = np.unique(exposure_dates[exposure_eligible])
    daily = []
    for date in observed_dates:
        day_rows = eligible & (dates == date)
        exposure_rows = exposure_eligible & (exposure_dates == date)
        observed = exposure_local[exposure_rows]
        minute = np.asarray(observed.hour * 60 + observed.minute - 555)
        count = int(exposure_rows.sum())
        call, put = (int(np.sum(day_rows & (event_pred == side))) for side in (0, 1))
        daily.append({"trading_date": date, "observed_regular_candles": count,
            "complete_regular_session": count == 375,
            "first_observed_minute": int(minute.min()), "last_observed_minute": int(minute.max()),
            "missing_regular_minutes": 375 - count,
            "raw_qualified_prediction_bars": int(np.sum(day_rows & (raw != 2))) if raw is not None else None,
            "post_policy_prediction_bars": int(np.sum(day_rows & (pred != 2))),
            "CALL": call, "PUT": put, "actionable_events": call + put})
    counts = np.array([row["actionable_events"] for row in daily], dtype=int)
    n = len(counts)
    categories = {"zero": int(np.sum(counts == 0)), "one": int(np.sum(counts == 1)),
        "two_to_three": int(np.sum((counts >= 2) & (counts <= 3))), "more_than_three": int(np.sum(counts > 3))}
    signal_counts = lambda array: {name: int(np.sum(eligible & (array == side))) for side, name in enumerate(("CALL", "PUT"))}
    return {"horizon_bars": horizon_bars, "regular_session_definition": "Observed IST candle opens 09:15 inclusive to 15:30 exclusive; explicit Muhurat flags excluded; no synthetic holiday dates.",
        "exposure_definition": "All observed regular-session dates, including zero-event and partial-data dates; completeness is retrospective metadata only.",
        "deduplication": details["deduplication"], "observed_regular_sessions": n,
        "complete_regular_sessions": sum(row["complete_regular_session"] for row in daily),
        "partial_regular_sessions": sum(not row["complete_regular_session"] for row in daily),
        "raw_qualified_prediction_bars": int(np.sum(eligible & (raw != 2))) if raw is not None else None,
        "raw_qualified_signal_counts": signal_counts(raw) if raw is not None else None,
        "post_policy_prediction_bars": int(np.sum(eligible & (pred != 2))),
        "post_policy_signal_counts": signal_counts(pred),
        "actionable_event_count": int(np.sum(event_pred != 2)), "actionable_signal_counts": signal_counts(event_pred),
        "overlap_suppressed_prediction_bars": int(details["overlap_mask"].sum()),
        "excluded_nonregular_or_muhurat_prediction_bars": int(np.sum(~eligible & (pred != 2))),
        "mean_events_per_session": float(counts.mean()) if n else None,
        "median_events_per_session": float(np.median(counts)) if n else None,
        "minimum_events_per_session": int(counts.min()) if n else None,
        "maximum_events_per_session": int(counts.max()) if n else None,
        "event_count_distribution": {str(value): int(np.sum(counts == value)) for value in np.unique(counts)},
        "session_categories": categories,
        "session_percentages": {key: 100 * value / n if n else None for key, value in categories.items()},
        "average_two_to_three_objective_met": bool(n and 2 <= counts.mean() <= 3),
        "daily": daily, "events": details["events"]}
