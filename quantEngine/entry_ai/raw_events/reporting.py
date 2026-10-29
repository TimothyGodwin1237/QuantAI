"""Matched chronological classification, actionable-event and opportunity reports.

Future prices enter retrospective opportunity scoring only. They never select a
prediction, reset its state, or create an actionable event. The fixed attribution
order is descriptive: overlapping vetoes do not identify causal effects.
"""
from dataclasses import asdict
from pathlib import Path

import numpy as np
import pandas as pd

from entry_ai.decision.classification_policy import confidence_decisions
from entry_ai.evaluation.actionable import (
    actionable_metrics, deduplicate_actionable_events, regular_session_mask,
)
from entry_ai.raw_events.opportunities import OpportunityConfig, build_opportunity_events
from entry_ai.raw_events.metrics import binary_report, signal_metrics, wilson_interval

HORIZON = 24
OPPORTUNITY = OpportunityConfig()
ORDER = (
    "population.base_available", "population.options_available",
    "population.clock_allowed", "population.event_trigger", "population.setup_allowed",
    "candidate_event", "desired_direction", "setup.finite_context",
    "setup.directional_trigger", "setup.minimum_strength", "setup.maximum_strength",
    "setup.structural_trend_5m", "setup.structural_trend_15m",
    "setup.structural_vwap_15m", "setup.structural_vwap_slope_15m",
    "setup.session_window", "setup.vwap_atr_within_bound",
    "setup.candle_streak_signed_within_bound", "structural_setup",
    "price_action_trigger", "minimum_price_strength", "maximum_price_strength",
    "trend_alignment", "structural_alignment", "session_window",
    "stage1_move", "direction_margin", "direction_confidence",
    "confirmation", "cooldown", "actionable_episode", "one_to_one_matching",
)


def _positions(values, size, name):
    values = np.asarray(values)
    if (values.ndim != 1 or not np.issubdtype(values.dtype, np.integer)
            or (len(values) and (values[0] < 0 or values[-1] >= size
                                or np.any(np.diff(values) <= 0)))):
        raise ValueError(f"{name} must contain increasing unique in-range integer positions")
    return values


def _flags(frame):
    if "is_muhurat" not in frame:
        return np.zeros(len(frame), dtype=bool)
    flags = frame.is_muhurat.to_numpy()
    if flags.dtype != bool:
        raise ValueError("is_muhurat must contain nonmissing booleans")
    return flags


def _validate(frame, sessions, positions, exposure_positions, *, evaluation_stop=None):
    positions = _positions(positions, len(frame), "positions")
    exposure = _positions(exposure_positions, len(frame), "exposure_positions")
    times = pd.DatetimeIndex(pd.to_datetime(frame.timestamp, utc=True))
    flags = _flags(frame)
    regular = regular_session_mask(times, flags)
    session = np.asarray(sessions)
    if session.shape != (len(frame),) or pd.isna(session).any():
        raise ValueError("Session IDs must align with the full frame")
    if not len(positions) or not len(exposure):
        raise ValueError("Nonempty prediction and exposure windows required")
    if not regular[positions].all() or not regular[exposure].all():
        raise ValueError("Prediction and exposure positions must be regular-session rows")
    cutoff = pd.Timestamp("2026-01-01", tz="UTC") if evaluation_stop is None else pd.Timestamp(evaluation_stop)
    if (times[exposure] >= cutoff).any():
        raise ValueError("This research report excludes the inspected 2026 period")
    if not np.isin(positions, exposure).all():
        raise ValueError("Prediction positions must belong to exposure")
    # Missing labels/option data must not remove observable rows and reset state.
    if not np.array_equal(positions, exposure):
        raise ValueError("Predict the full observable timeline, including unknown-label rows")
    dates = times.tz_convert("Asia/Kolkata").strftime("%Y-%m-%d").to_numpy()
    segment = np.cumsum(np.r_[True, (np.diff(times.as_unit("ns").asi8) != 60_000_000_000)
        | (session[1:] != session[:-1]) | (dates[1:] != dates[:-1])
        | (flags[1:] != flags[:-1])])
    return positions, exposure, times, session, flags, segment


def _signals(labels, predictions, session):
    if not len(labels):
        return None
    result = signal_metrics(labels, predictions, session)
    result["confusion_matrix_order"] = ["CALL", "PUT", "NO_TRADE"]
    result["confusion_matrix_axes"] = "rows=actual; columns=predicted"
    for side in ("CALL", "PUT"):
        result["per_side"][side]["recall"] = result["per_class"][side]["recall"]
        result["per_side"][side]["actual_support"] = result["per_class"][side]["support"]
    return result


def _binary(target, scores, class_names):
    if not len(target):
        return None
    result = binary_report(target, scores)
    matrix = np.asarray(result["confusion_matrix"])
    result["accuracy_wilson_95"] = wilson_interval(int(np.trace(matrix)), len(target))
    for side, name in enumerate(("PUT", "CALL")):
        result["per_class"][name]["predicted_count"] = int(matrix[:, side].sum())
        result["per_class"][name]["precision_wilson_95"] = wilson_interval(int(matrix[side, side]), int(matrix[:, side].sum()))
        result["per_class"][name]["recall_wilson_95"] = wilson_interval(int(matrix[side, side]), int(matrix[side].sum()))
    if class_names != ["PUT", "CALL"]:
        result["per_class"] = {new: result["per_class"][old]
                               for old, new in zip(("PUT", "CALL"), class_names)}
        for row in result["calibration_bins"]:
            row["positive_frequency"] = row.pop("call_frequency")
        result["confusion_matrix_order"] = class_names
    return result


def _opportunities(frame, sessions, positions, exposure, labels, event_pred,
                   candidate_side, trace, segment, events):
    """One event can capture at most one frozen large-move opportunity."""
    if events is None:
        events = build_opportunity_events(frame, sessions, positions[labels >= 0],
            OPPORTUNITY, exposure_positions=exposure)
    if events.attrs.get("config") != asdict(OPPORTUNITY):
        raise ValueError("Opportunity cache must preserve the fixed explicit geometry")
    known = set(positions[labels >= 0])
    if not set(events.anchor_position.astype(int)).issubset(known):
        raise ValueError("Opportunity anchors must have known primary labels in this window")
    gates = {} if trace is None else dict(trace["gate_masks"])
    gates["candidate_event"] = candidate_side != 2
    if trace is not None:
        gates["confirmation"] = trace["confirmation"]["passed"]
        gates["cooldown"] = trace["cooldown"]["passed"]
    gates["actionable_episode"] = event_pred != 2
    order = [key for key in ORDER if key in gates or key in ("desired_direction", "one_to_one_matching")]
    if set(gates) - set(order):
        raise ValueError(f"Unaccounted policy gates: {sorted(set(gates)-set(order))}")
    independent = dict.fromkeys(order, 0)
    cumulative = dict.fromkeys(order, 0)
    failures = {"no_eligible_early_window": 0, **dict.fromkeys(order, 0)}
    close = frame.close.to_numpy(float)
    records, used = [], set()
    exposure_set = set(exposure)
    for record in events.to_dict("records"):
        anchor, hit, end, direction = (int(record[key]) for key in
                                      ("anchor_position", "hit_position", "end_position", "direction"))
        if (not 0 <= anchor < hit <= end < len(frame) or end != anchor+OPPORTUNITY.horizon
                or direction not in (0, 1) or segment[anchor] != segment[end]
                or not set(range(anchor, end+1)).issubset(exposure_set)
                or not np.isfinite(record["threshold_return"]) or record["threshold_return"] <= 0):
            raise ValueError("Opportunity does not match this complete observed session")
        left = np.searchsorted(positions, max(anchor-OPPORTUNITY.signal_lookback, hit-HORIZON))
        right = np.searchsorted(positions, hit)
        local = np.arange(left, right)
        sign = 1 if direction == 0 else -1
        room = 1-sign*(close[positions[local]]/close[anchor]-1)/record["threshold_return"]
        eligible = (segment[positions[local]] == segment[anchor]) & np.isfinite(room) & (room >= .5-1e-12)
        active = eligible.copy()
        first = None if active.any() else "no_eligible_early_window"
        for name in order:
            if name == "desired_direction":
                passed = candidate_side[local] == direction
            elif name == "one_to_one_matching":
                passed = np.array([int(p) not in used for p in positions[local]], dtype=bool)
            else:
                passed = np.asarray(gates[name], bool)[local]
            independent[name] += int(np.any(eligible & passed))
            active &= passed
            cumulative[name] += int(active.any())
            if first is None and not active.any():
                first = name
        match = int(positions[local[np.flatnonzero(active)[0]]]) if active.any() else None
        if match is not None:
            used.add(match)
        else:
            failures[first] += 1
        # This is overlapping-opportunity availability, not a count of blocked trades.
        overlap = (trace is not None and np.any(eligible & (candidate_side[local] == direction)
                   & trace["cooldown"]["passed"][local] & (event_pred[local] == 2)))
        records.append({**record, "captured": match is not None, "matched_signal_position": match,
            "remaining_target_fraction": float(room[np.flatnonzero(positions[local] == match)[0]]) if match is not None else None,
            "first_failed_gate": first, "overlapping_post_policy_candidate": bool(overlap)})
    count, captured = len(records), len(used)
    sides = {}
    for direction, name in enumerate(("CALL", "PUT")):
        subset = [r for r in records if r["direction"] == direction]
        hits = sum(r["captured"] for r in subset)
        sides[name] = {"opportunities": len(subset), "captured": hits, "missed": len(subset)-hits,
                      "capture_rate": hits/len(subset) if subset else None,
                      "capture_wilson_95": wilson_interval(hits, len(subset))}
    assert sum(failures.values()) == count-captured
    return {"config": asdict(OPPORTUNITY), "opportunity_count": count, "captured": captured,
        "missed": count-captured, "capture_rate": captured/count if count else None,
        "missed_rate": (count-captured)/count if count else None,
        "capture_wilson_95": wilson_interval(captured, count), "per_side": sides,
        "matching_rule": "Earliest same-direction actionable event from anchor-5 through strictly before first-hit, in the same contiguous session, with >=50% target room and hit<=signal+24; one signal matches at most one opportunity.",
        "gate_order": order, "independent_gate_availability": independent,
        "cumulative_gate_availability": cumulative, "first_failed_gate_counts": failures,
        "overlapping_post_policy_opportunities": sum(r["overlapping_post_policy_candidate"] for r in records),
        "attribution_scope": "Descriptive fixed-order funnel over early candidate rows. Vetoes overlap; this is not counterfactual causal attribution. Without stored trace only candidate direction/actionable/matching gates are available.",
        "events": records}


def _report(frame, sessions, positions, exposure, labels, move, call, native,
            raw, decisions, candidate_side, trace, opportunities, *, evaluation_stop=None):
    positions, exposure, times, session, flags, segment = _validate(frame, sessions, positions, exposure, evaluation_stop=evaluation_stop)
    if any(np.asarray(value).shape != positions.shape for value in
           (labels, move, call, native, raw, decisions, candidate_side)):
        raise ValueError("All reporting arrays must align with prediction positions")
    if not np.isin(labels, [-1, 0, 1, 2]).all():
        raise ValueError("Primary labels must use -1 unknown, 0 CALL, 1 PUT, 2 NO_TRADE")
    if any(not np.isin(value, [0, 1, 2]).all() for value in (raw, decisions, candidate_side)):
        raise ValueError("Saved decisions must use CALL=0, PUT=1, NO_TRADE=2")
    if any(not np.isfinite(value).all() or np.any((value < 0) | (value > 1)) for value in (move, call)):
        raise ValueError("All saved scores must be finite probabilities")
    event_pred, _ = deduplicate_actionable_events(times[positions], decisions,
        horizon_bars=HORIZON, is_muhurat=flags[positions])
    known = labels >= 0
    native_known = known & native
    native_moves = native_known & (labels != 2)
    frequency = actionable_metrics(times[positions], decisions, horizon_bars=HORIZON,
        raw_qualified_decisions=raw, exposure_timestamps=times[exposure],
        is_muhurat=flags[positions], exposure_is_muhurat=flags[exposure])
    counts = np.array([day["actionable_events"] for day in frequency["daily"]])
    rng = np.random.default_rng(271024)
    means = counts[rng.integers(0, len(counts), size=(2000, len(counts)))].mean(1)
    frequency["mean_events_per_session_bootstrap_95"] = np.quantile(means, [.025, .975]).tolist()
    frequency["uncertainty_scope"] = "Descriptive session-resampling interval; not adjusted for serial dependence or model/policy selection."
    metrics = {"horizon_bars": HORIZON,
        "period": {"prediction_start": times[positions[0]].isoformat(), "prediction_end": times[positions[-1]].isoformat(),
                   "exposure_start": times[exposure[0]].isoformat(), "exposure_end": times[exposure[-1]].isoformat()},
        "prediction_rows": len(positions), "known_primary_rows": int(known.sum()),
        "unknown_primary_rows": int((~known).sum()), "native_candidate_rows": int(native.sum()),
        "unknown_label_post_policy_signals": int(np.sum(~known & (decisions != 2))),
        "unknown_label_actionable_events": int(np.sum(~known & (event_pred != 2))),
        "stage1_native": _binary((labels[native_known] != 2).astype(int), move[native_known], ["NO_TRADE", "MOVE"]),
        "stage2_native": _binary((labels[native_moves] == 0).astype(int), call[native_moves], ["PUT", "CALL"]),
        "raw_qualified": _signals(labels[known], raw[known], session[positions][known]),
        "post_policy": _signals(labels[known], decisions[known], session[positions][known]),
        "actionable": _signals(labels[known], event_pred[known], session[positions][known]),
        "frequency": frequency,
        "opportunities": _opportunities(frame, sessions, positions, exposure, labels, event_pred,
                                         candidate_side, trace, segment, opportunities),
        "scope": "Pre-2026 chronological research; shared primary production labels, full observable inference timeline, classification only on known labels. No independent fresh-holdout claim or acceptance override."}
    predictions = pd.DataFrame({"position": positions, "timestamp": times[positions], "label": labels,
        "move_score": move, "call_score": call, "raw_qualified": raw, "decision": decisions,
        "actionable_event": event_pred, "native_candidate": native, "candidate_side": candidate_side})
    return metrics, predictions


def evaluate(frame, sessions, positions, labels, move_scores, call_scores, policy, context,
             *, exposure_positions, native_mask, opportunities=None, evaluation_stop=None):
    """Return (metrics, prediction DataFrame, trace), preserving all observable rows."""
    positions, exposure, _, session, _, _ = _validate(frame, sessions, positions, exposure_positions, evaluation_stop=evaluation_stop)
    labels, native = np.asarray(labels), np.asarray(native_mask)
    if labels.shape != (len(frame),) or native.shape != positions.shape or native.dtype != bool:
        raise ValueError("Full labels and local boolean native_mask are required")
    move, call = np.asarray(move_scores, float), np.asarray(call_scores, float)
    decisions, reasons, trace = confidence_decisions(move, call, positions, session[positions],
        policy, context=context, return_trace=True)
    for name in ("base_available", "options_available", "clock_allowed", "event_trigger", "setup_allowed"):
        key = "research_" + name
        if context is not None and key in context:
            mask = np.asarray(context[key])
            if mask.shape != positions.shape or mask.dtype != bool:
                raise ValueError(f"{key} must contain aligned boolean diagnostics")
            if np.any(trace["raw_qualified_mask"] & ~mask):
                raise ValueError(f"{key} contradicts qualified production predictions")
            trace["gate_masks"]["population." + name] = mask.copy()
    candidate_side = (np.asarray(context.get("research_causal_side", context["price_action_side"]), dtype=np.int8)
                      if policy.direction_source == "price_action" else np.where(call >= .5, 0, 1))
    if np.any((decisions != 2) & (candidate_side != decisions)):
        raise ValueError("Causal candidate directions disagree with emitted production decisions")
    metrics, predictions = _report(frame, sessions, positions, exposure, labels[positions], move, call, native,
        trace["raw_qualified_decisions"], decisions, candidate_side, trace, opportunities, evaluation_stop=evaluation_stop)
    if evaluation_stop is not None:
        metrics['scope'] = 'Historical out-of-sample scoring of frozen predictions; inspected period, not a blind holdout.'
    metrics["policy"] = asdict(policy)
    metrics["policy_ordered_funnel"] = trace["ordered_funnel"]
    predictions["reason"] = reasons
    return metrics, predictions, trace


def aggregate_predictions(predictions, frame, sessions, *, exposure_positions):
    """Recompute pooled reports from nonoverlapping saved windows, without tuning.

    Input is an iterable of DataFrames or CSV paths. Native metrics remain pooled
    native-population diagnostics, not matched-population architecture evidence.
    Complete policy veto traces are not recoverable from prediction CSVs.
    """
    tables = [pd.read_csv(value) if isinstance(value, (str, Path)) else value.copy() for value in predictions]
    saved = pd.concat(tables, ignore_index=True).sort_values("position").reset_index(drop=True)
    stored_times = pd.DatetimeIndex(pd.to_datetime(saved.timestamp, utc=True))
    actual_times = pd.DatetimeIndex(pd.to_datetime(frame.timestamp, utc=True))[saved.position.to_numpy()]
    if not stored_times.equals(actual_times):
        raise ValueError("Saved timestamps do not match full-frame positions")
    native = saved.native_candidate
    if native.dtype != bool:
        mapped = native.map({"True": True, "False": False, 1: True, 0: False})
        if mapped.isna().any():
            raise ValueError("Invalid saved native_candidate values")
        native = mapped.astype(bool)
    result, rebuilt = _report(frame, sessions, saved.position.to_numpy(), exposure_positions,
        saved.label.to_numpy(), saved.move_score.to_numpy(), saved.call_score.to_numpy(), native.to_numpy(),
        saved.raw_qualified.to_numpy(), saved.decision.to_numpy(), saved.candidate_side.to_numpy(), None, None)
    if not np.array_equal(rebuilt.actionable_event, saved.actionable_event):
        raise ValueError("Saved event deduplication disagrees with replay over pooled windows")
    return result, rebuilt
