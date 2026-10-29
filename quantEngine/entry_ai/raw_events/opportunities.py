"""Retrospective large-move coverage; never an input to signal decisions.

The primary production labels are unchanged. These supplementary events use a
separate, explicit geometry and a conservative anchor-based capture definition.
"""
from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class OpportunityConfig:
    horizon: int = 30
    minimum_move: float = .0015
    atr_multiple: float = 3.
    signal_lookback: int = 5

    def __post_init__(self):
        for name, minimum in (("horizon", 1), ("signal_lookback", 0)):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
                raise ValueError(f"{name} must be an integer >= {minimum}")
        if not np.isfinite([self.minimum_move, self.atr_multiple]).all() or min(self.minimum_move, self.atr_multiple) <= 0:
            raise ValueError("Opportunity barriers must be positive and finite")


EVENT_COLUMNS = [
    "anchor_position", "hit_position", "end_position", "direction",
    "threshold_return", "anchor_timestamp", "decision_as_of", "hit_timestamp",
    "hit_as_of", "observed_move_return", "time_to_hit_minutes", "trading_date",
]
CAPTURE_ROOM_FRACTION = .5


def _positions(values, size, name):
    values = np.asarray(values)
    if values.ndim != 1 or (len(values) and not np.issubdtype(values.dtype, np.integer)):
        raise ValueError(f"{name} must be a one-dimensional integer array")
    values = values.astype(np.int64)
    if len(values) and (values[0] < 0 or values[-1] >= size or np.any(np.diff(values) <= 0)):
        raise ValueError(f"{name} must be unique increasing in-range positions")
    return values


def _context(frame, sessions, positions, exposure_positions):
    if len(sessions) != len(frame):
        raise ValueError("Session rows must align with candles")
    times = pd.DatetimeIndex(pd.to_datetime(frame["timestamp"], utc=True))
    if times.hasnans or not times.is_monotonic_increasing or not times.is_unique:
        raise ValueError("Candle timestamps must be unique and increasing")
    session = np.asarray(sessions)
    if session.ndim != 1 or pd.isna(session).any():
        raise ValueError("Sessions must be a complete one-dimensional array")
    positions = _positions(positions, len(frame), "positions")
    if exposure_positions is None:
        exposure_positions = np.arange(positions[0], positions[-1] + 1) if len(positions) else np.array([], dtype=int)
    exposure = _positions(exposure_positions, len(frame), "exposure_positions")
    included = np.zeros(len(frame), dtype=bool)
    included[exposure] = True
    if not included[positions].all():
        raise ValueError("Every scored position must be inside observed exposure")
    dates = np.asarray(times.tz_convert("Asia/Kolkata").date)
    if len(frame):
        breaks = np.r_[True, (np.diff(times.as_unit("ns").asi8) != 60_000_000_000)
                       | (session[1:] != session[:-1]) | (dates[1:] != dates[:-1])]
        segment = np.cumsum(breaks)
    else:
        segment = np.array([], dtype=int)
    return times, dates, segment, positions, exposure, included


def build_opportunity_events(frame, sessions, positions, config=OpportunityConfig(), *, exposure_positions=None):
    """Freeze first-close-passage events before comparing emitted signals.

    Anchors are the supplied evaluation positions. A complete future horizon
    must be observed inside exposure and one contiguous trading session. The
    earliest qualifying anchor consumes its entire horizon, even if its hit is
    earlier. This prevents overlapping labels from becoming multiple chances.
    """
    times, dates, segment, anchors, exposure, included = _context(frame, sessions, positions, exposure_positions)
    close, atr = (frame[name].to_numpy(float) for name in ("close", "atr_pct"))
    valid_price = np.isfinite(close) & (close > 0) & included
    invalid_prefix = np.r_[0, np.cumsum(~valid_price)]
    right = anchors + config.horizon
    valid = right < len(frame)
    candidates = np.flatnonzero(valid)
    valid[candidates] &= (segment[anchors[candidates]] == segment[right[candidates]])
    valid[candidates] &= (invalid_prefix[right[candidates] + 1] - invalid_prefix[anchors[candidates]]) == 0
    valid &= np.isfinite(atr[anchors]) & (atr[anchors] > 0)
    eligible = anchors[valid]
    threshold = np.maximum(config.minimum_move, config.atr_multiple * atr[eligible])
    directions = np.full(len(eligible), 2, dtype=np.int8)
    hit_steps = np.zeros(len(eligible), dtype=np.int16)
    hit_returns = np.full(len(eligible), np.nan)
    for step in range(1, config.horizon + 1):
        change = close[eligible + step] / close[eligible] - 1
        unresolved = directions == 2
        up, down = unresolved & (change >= threshold), unresolved & (change <= -threshold)
        hit = up | down
        directions[up], directions[down] = 0, 1
        hit_steps[hit], hit_returns[hit] = step, change[hit]
    records = []
    blocked_until = -1
    for offset in np.flatnonzero(directions != 2):
        anchor = int(eligible[offset])
        if anchor <= blocked_until:
            continue
        hit = anchor + int(hit_steps[offset])
        blocked_until = anchor + config.horizon
        records.append({
            "anchor_position": anchor, "hit_position": hit, "end_position": blocked_until,
            "direction": int(directions[offset]), "threshold_return": float(threshold[offset]),
            "anchor_timestamp": times[anchor].isoformat(),
            "decision_as_of": (times[anchor] + pd.Timedelta(minutes=1)).isoformat(),
            "hit_timestamp": times[hit].isoformat(),
            "hit_as_of": (times[hit] + pd.Timedelta(minutes=1)).isoformat(),
            "observed_move_return": float(hit_returns[offset]),
            "time_to_hit_minutes": int(hit_steps[offset]), "trading_date": str(dates[anchor]),
        })
    events = pd.DataFrame(records, columns=EVENT_COLUMNS)
    events.attrs["config"] = asdict(config)
    events.attrs["eligible_anchor_count"] = int(len(eligible))
    events.attrs["candidate_anchor_count"] = int(len(anchors))
    events.attrs["observed_exposure_rows"] = int(len(exposure))
    return events


def daily_signal_metrics(frame, sessions, positions, decisions, *, exposure_positions=None):
    """Count actual signals per observed IST trading date, including zero days."""
    _, dates, _, positions, exposure, _ = _context(frame, sessions, positions, exposure_positions)
    decisions = np.asarray(decisions)
    if decisions.shape != positions.shape or not np.isin(decisions, [0, 1, 2]).all():
        raise ValueError("Decisions must align and use CALL=0, PUT=1, NO_TRADE=2")
    days = np.unique(dates[exposure])
    emitted = decisions != 2
    daily = []
    for day in days:
        same = dates[positions] == day
        call = int(np.sum(same & (decisions == 0)))
        put = int(np.sum(same & (decisions == 1)))
        daily.append({"trading_date": str(day), "CALL": call, "PUT": put, "signals": call + put})
    counts = np.array([row["signals"] for row in daily], dtype=int)
    return {
        "trading_days": len(days), "signal_count": int(emitted.sum()),
        "signal_counts": {"CALL": int(np.sum(decisions == 0)), "PUT": int(np.sum(decisions == 1))},
        "average_signals_per_day": float(counts.mean()) if len(counts) else None,
        "median_signals_per_day": float(np.median(counts)) if len(counts) else None,
        "zero_signal_days": int(np.sum(counts == 0)),
        "days_with_1_to_2_signals": int(np.sum((counts >= 1) & (counts <= 2))),
        "days_above_2_signals": int(np.sum(counts > 2)),
        "fraction_days_with_a_signal": float(np.mean(counts > 0)) if len(counts) else None,
        "minimum_daily_signals": int(counts.min()) if len(counts) else None,
        "maximum_daily_signals": int(counts.max()) if len(counts) else None,
        "daily": daily,
    }


def opportunity_capture_report(frame, sessions, positions, decisions, config=OpportunityConfig(), *, exposure_positions=None, events=None):
    """Compare distinct anticipation, detection, and remaining-room diagnostics.

    Timely capture uses the latest signal through the anchor close. Detection
    uses the latest directional state through the first-hit close, inclusive.
    Earlier correct signals superseded by an opposite within that diagnostic's
    matching window receive no credit. Remaining-room capture requires a
    surviving correct signal strictly before the hit with at least half the
    frozen anchor-to-target distance left. None of these are execution models.
    """
    times, _, segment, positions, _, included = _context(frame, sessions, positions, exposure_positions)
    decisions = np.asarray(decisions)
    if decisions.shape != positions.shape or not np.isin(decisions, [0, 1, 2]).all():
        raise ValueError("Decisions must align and use CALL=0, PUT=1, NO_TRADE=2")
    if events is None:
        events = build_opportunity_events(frame, sessions, positions, config, exposure_positions=exposure_positions)
    if events.attrs.get("config") != asdict(config):
        raise ValueError("Cached events require the same explicit opportunity configuration")
    signals = positions[decisions != 2]
    sides = decisions[decisions != 2]
    close = frame["close"].to_numpy(float)
    scored = np.zeros(len(frame), dtype=bool)
    scored[positions] = True
    records = []
    for event in events.to_dict("records"):
        anchor, hit = int(event["anchor_position"]), int(event["hit_position"])
        if not (0 <= anchor < hit < len(frame) and included[anchor] and scored[anchor] and hit <= anchor + config.horizon
                and segment[anchor] == segment[hit] and event["direction"] in (0, 1)):
            raise ValueError("Cached opportunity does not match the evaluation context")
        index = int(np.searchsorted(signals, anchor, side="right")) - 1
        recent = index >= 0 and anchor - signals[index] <= config.signal_lookback and segment[signals[index]] == segment[anchor]
        timely = bool(recent and sides[index] == event["direction"])
        matched = np.flatnonzero((signals >= anchor - config.signal_lookback) & (signals <= hit)
                                 & (segment[signals] == segment[anchor]))
        detected = bool(len(matched) and sides[matched[-1]] == event["direction"])
        active = np.array([], dtype=int)
        room_positions = np.array([], dtype=int)
        remaining = np.array([], dtype=float)
        if detected:
            opposites = np.flatnonzero(sides[matched] != event["direction"])
            active = matched[int(opposites[-1]) + 1:] if len(opposites) else matched
            sign = 1 if event["direction"] == 0 else -1
            remaining = 1 - sign * (close[signals[active]] / close[anchor] - 1) / event["threshold_return"]
            room_positions = np.flatnonzero((signals[active] < hit) & (remaining >= CAPTURE_ROOM_FRACTION - 1e-12))
        late = signals[active][signals[active] > anchor]
        detection_position = int(signals[active[0]]) if len(active) else None
        room_index = int(room_positions[0]) if len(room_positions) else None
        room_position = int(signals[active[room_index]]) if room_index is not None else None
        latest = int(signals[index]) if recent else None
        record = {**event, "captured": timely,
            "detected_before_first_hit": detected,
            "detection_signal_position": detection_position,
            "detection_latency_minutes": detection_position - anchor if detected else None,
            "captured_with_room": room_position is not None,
            "room_capture_signal_position": room_position,
            "room_capture_latency_minutes": room_position - anchor if room_position is not None else None,
            "remaining_target_fraction": float(remaining[room_index]) if room_index is not None else None,
            "latest_recent_signal_position": latest,
            "latest_recent_signal_direction": int(sides[index]) if recent else None,
            "capture_signal_position": latest if timely else None,
            "signal_lead_minutes": int(anchor - signals[index]) if timely else None,
            "signal_available_as_of": (times[signals[index]] + pd.Timedelta(minutes=1)).isoformat() if timely else None,
            "late_same_direction_signal_position": int(late[0]) if len(late) else None,
            "late_signal_delay_minutes": int(late[0] - anchor) if len(late) else None,
            "miss_reason": None if timely else "OPPOSITE_RECENT_SIGNAL" if recent else "NO_RECENT_SIGNAL"}
        records.append(record)
    per_side = {}
    for side, name in ((0, "CALL"), (1, "PUT")):
        subset = [event for event in records if event["direction"] == side]
        captured = sum(event["captured"] for event in subset)
        per_side[name] = {"opportunities": len(subset), "captured": captured, "missed": len(subset) - captured,
                          "capture_rate": captured / len(subset) if subset else None}
        for metric in ("detected_before_first_hit", "captured_with_room"):
            count = sum(event[metric] for event in subset)
            per_side[name][metric] = count
            per_side[name][f"{metric}_rate"] = count / len(subset) if subset else None
    captured = sum(event["captured"] for event in records)
    detected_count = sum(event["detected_before_first_hit"] for event in records)
    room_count = sum(event["captured_with_room"] for event in records)
    leads = [event["signal_lead_minutes"] for event in records if event["captured"]]
    detection_delays = [event["detection_latency_minutes"] for event in records if event["detected_before_first_hit"]]
    room_delays = [event["room_capture_latency_minutes"] for event in records if event["captured_with_room"]]
    return {
        "config": asdict(config), "opportunity_count": len(records), "captured": captured,
        "missed": len(records) - captured, "capture_rate": captured / len(records) if records else None,
        "late_detections_among_missed": sum(not event["captured"] and event["late_same_direction_signal_position"] is not None for event in records),
        "detected_before_first_hit": detected_count,
        "detected_before_first_hit_rate": detected_count / len(records) if records else None,
        "detection_includes_first_hit_close": True,
        "captured_with_room": room_count,
        "captured_with_room_rate": room_count / len(records) if records else None,
        "minimum_remaining_target_fraction": CAPTURE_ROOM_FRACTION,
        "mean_detection_latency_minutes": float(np.mean(detection_delays)) if detection_delays else None,
        "mean_room_capture_latency_minutes": float(np.mean(room_delays)) if room_delays else None,
        "mean_timely_signal_lead_minutes": float(np.mean(leads)) if leads else None,
        "per_side": per_side,
        "daily_frequency": daily_signal_metrics(frame, sessions, positions, decisions, exposure_positions=exposure_positions),
        "events": records,
        "scope": "Supplementary retrospective first-close-excursion opportunities; primary classification labels unchanged. "
                 "Earliest qualifying anchors consume a full horizon. Only signals available at or before the anchor close receive timely credit. "
                 "Detection separately includes the first-hit close; remaining-room capture requires an earlier close with at least 50% of the frozen target distance left. "
                 "Later opposite signals invalidate earlier correct detection only within the corresponding matching window. "
                 "Anchor-dependent coverage is not trade profitability, unbiased forecast performance, or a policy input.",
    }
