from dataclasses import asdict, dataclass
from itertools import product

import numpy as np

from entry_ai.evaluation.classification import classification_metrics


@dataclass(frozen=True)
class ConfidencePolicy:
    move_threshold: float
    call_threshold: float
    put_threshold: float
    minimum_direction_margin: float = .40
    cooldown_bars: int = 20
    reversal_cooldown_bars: int | None = None
    confirmation_bars: int = 1
    direction_source: str = "model"
    minimum_price_strength: float = .75

    def __post_init__(self):
        values = [self.move_threshold, self.call_threshold, self.put_threshold,
                  self.minimum_direction_margin]
        if not np.isfinite(values).all() or any(not 0 <= x <= 1 for x in values):
            raise ValueError("Confidence cutoffs must be finite and in [0, 1]")
        if self.direction_source not in {"model", "price_action"}:
            raise ValueError("Unknown direction source")
        floor = .5 if self.direction_source == "model" else .25
        if min(values[:3]) < floor or self.minimum_direction_margin < .05:
            raise ValueError("Require majority confidence and at least 0.05 direction margin")
        if not np.isfinite(self.minimum_price_strength) or self.minimum_price_strength <= 0:
            raise ValueError("Price strength must be positive and finite")
        if isinstance(self.cooldown_bars, bool) or not isinstance(self.cooldown_bars, int) or self.cooldown_bars < 1:
            raise ValueError("cooldown_bars must be a positive integer")
        for value in [self.confirmation_bars, self.reversal_cooldown_bars]:
            if value is not None and (isinstance(value, bool) or not isinstance(value, int) or value < 1):
                raise ValueError("Confirmation and reversal cooldown must be positive integers")


def confidence_decisions(move_scores, call_scores, positions, sessions, policy, return_reasons=False, context=None):
    move, call = np.asarray(move_scores), np.asarray(call_scores)
    positions, sessions = np.asarray(positions), np.asarray(sessions)
    if not (move.ndim == 1 and move.shape == call.shape == positions.shape == sessions.shape):
        raise ValueError("Scores, positions, and sessions must align")
    if not np.isfinite(move).all() or not np.isfinite(call).all() or np.any((move < 0) | (move > 1) | (call < 0) | (call > 1)):
        raise ValueError("Scores must be in [0, 1]")
    if np.any(np.diff(positions) <= 0):
        raise ValueError("Positions must increase chronologically")
    qualified = (move >= policy.move_threshold) & (np.abs(2 * call - 1) + 1e-12 >= policy.minimum_direction_margin)
    sides = np.where(call >= .5, 0, 1)
    qualified &= np.where(sides == 0, call >= policy.call_threshold, 1 - call >= policy.put_threshold)
    if policy.direction_source == "price_action":
        if context is None:
            raise ValueError("Price-action policy requires causal candle context")
        sides = np.asarray(context["price_action_side"])
        strength = np.asarray(context["price_action_strength"])
        if (sides.shape != move.shape or strength.shape != move.shape or not np.isfinite(strength).all()
                or not np.isin(sides, [0, 1, 2]).all()):
            raise ValueError("Price-action context must align and be finite")
        qualified = ((sides != 2) & (strength >= policy.minimum_price_strength) & (move >= policy.move_threshold)
            & (np.abs(2 * call - 1) + 1e-12 >= policy.minimum_direction_margin)
            & np.where(sides == 0, call >= policy.call_threshold, 1 - call >= policy.put_threshold))
    decisions = np.full(len(move), 2, dtype=np.int8)
    reasons = np.full(len(move), "STAGE1_BELOW_THRESHOLD", dtype=object)
    reasons[move >= policy.move_threshold] = "DIRECTION_BELOW_THRESHOLD"
    if policy.direction_source == "price_action":
        reasons[(move >= policy.move_threshold)] = "MODEL_DIRECTION_VETO"
        reasons[strength < policy.minimum_price_strength] = "PRICE_MOVEMENT_TOO_SMALL"
        reasons[sides == 2] = "NO_CONFIRMED_PRICE_MOVEMENT"
    last_position, last_session, last_side = -policy.cooldown_bars, None, None
    streak = 0
    for i in np.flatnonzero(qualified):
        contiguous = i > 0 and sessions[i] == sessions[i-1] and positions[i] == positions[i-1] + 1
        streak = streak + 1 if contiguous and qualified[i-1] and sides[i] == sides[i-1] else 1
        if streak < policy.confirmation_bars:
            reasons[i] = "AWAITING_DIRECTION_CONFIRMATION"
            continue
        reverse = last_side is not None and sides[i] != last_side
        cooldown = (policy.reversal_cooldown_bars if reverse and policy.reversal_cooldown_bars is not None
                    else policy.cooldown_bars)
        if sessions[i] == last_session and positions[i] - last_position < cooldown:
            reasons[i] = "REVERSAL_COOLDOWN" if reverse else "SAME_DIRECTION_COOLDOWN"
            continue
        decisions[i] = sides[i]
        reasons[i] = "REVERSAL_SIGNAL" if reverse and sessions[i] == last_session else "SIGNAL"
        if policy.direction_source == "price_action":
            reasons[i] = "PRICE_ACTION_" + reasons[i]
        last_position, last_session, last_side = positions[i], sessions[i], sides[i]
    return (decisions, reasons) if return_reasons else decisions


def coverage_ok(metrics):
    annual = metrics.get("annualized_signal_count")
    return bool(annual is not None and 50 <= annual <= 100)


def validation_buffer_ok(metrics):
    return coverage_ok(metrics) and metrics["resolved_signal_count"] >= 10


def precision_ok(metrics):
    value = metrics["resolved_directional_precision"]
    return value is not None and value >= .80


def selection_key(metrics):
    """Rank accepted candidates first; rejected ones remain diagnostic only."""
    resolved = metrics["resolved_signal_count"]
    p = metrics["resolved_directional_precision"] or 0.
    z = 1.96
    lower = ((p + z * z / (2 * resolved) - z * np.sqrt(p * (1 - p) / resolved + z * z / (4 * resolved * resolved)))
             / (1 + z * z / resolved)) if resolved else 0.
    annual = metrics.get("annualized_signal_count") or 0.
    supported = resolved >= 10
    accepted = precision_ok(metrics) and validation_buffer_ok(metrics)
    return (int(accepted), int(supported), int(coverage_ok(metrics)), lower,
            metrics["strict_directional_precision"], -abs(annual - 75))


def select_confidence_policy(labels, move_scores, call_scores, positions, sessions, cooldown_bars, exposure_sessions=None,
                             profile="sniper", context=None):
    """Tune on validation only. A sub-80% policy is never accepted for promotion.

    Return the strongest rejected diagnostic policy if the feasible set is empty,
    so a failed run remains inspectable without pretending the target was met.
    """
    if profile == "active_moves":
        return select_active_policy(labels, move_scores, call_scores, positions, sessions, exposure_sessions, context)
    if profile != "sniper":
        raise ValueError("Unknown policy profile")
    move_scores, call_scores = np.asarray(move_scores), np.asarray(call_scores)
    labels = np.asarray(labels)
    known = labels >= 0
    exposure = np.asarray(sessions if exposure_sessions is None else exposure_sessions)
    if not known.any():
        raise ValueError("Policy selection requires known validation outcomes")
    quantiles = {"move": [.80, .90, .95, .98, .99], "call": [.98, .99, .995, .999],
                 "put": [.98, .99, .995, .999]}
    floors = {"move": .60, "call": .70, "put": .70}
    fixed = {"move": [.70, .80, .90], "call": [.75, .80, .85, .90, .95],
             "put": [.75, .80, .85, .90, .95]}
    grids = {name: np.unique(np.r_[np.maximum(floors[name], np.quantile(scores, quantiles[name])), fixed[name]])
             for name, scores in [("move", move_scores), ("call", call_scores), ("put", 1 - call_scores)]}
    margins = [.40, .50, .60]
    best, evaluated, feasible, passing, precision_rejected = None, 0, 0, 0, 0
    for move, call, put, margin in product(grids["move"], grids["call"], grids["put"], margins):
        policy = ConfidencePolicy(float(move), float(call), float(put), float(margin), cooldown_bars)
        decisions = confidence_decisions(move_scores, call_scores, positions, sessions, policy)
        metrics = classification_metrics(labels[known], decisions[known], exposure[known])
        key = selection_key(metrics)
        accepted = precision_ok(metrics) and validation_buffer_ok(metrics)
        evaluated += 1
        feasible += coverage_ok(metrics)
        passing += accepted
        precision_rejected += not precision_ok(metrics)
        if best is None or key > best["selection_key"]:
            best = {"policy": asdict(policy), "metrics": metrics, "selection_key": key, "accepted": bool(accepted)}
    best["search"] = {
        "selection_data": "validation_only", "quantiles": quantiles, "threshold_floors": floors,
        "fixed_thresholds": fixed, "direction_margin_grid": margins,
        "candidates_evaluated": evaluated, "coverage_feasible_candidates": feasible,
        "accepted_candidates": passing, "precision_rejected_candidates": precision_rejected,
        "threshold_grids": {name: grid.tolist() for name, grid in grids.items()},
        "minimum_resolved_directional_precision": .80, "minimum_resolved_signal_count": 10,
        "minimum_annualized_signal_count": 50, "maximum_annualized_signal_count": 100,
        "annualization": "252 observed trading sessions per year; no calendar-day padding",
        "minimum_direction_margin": .40,
        "ranking": "accepted candidates; resolved sample support; annual coverage; Wilson lower bound; strict precision; distance from 75/year",
        "coverage_constraint_satisfied": bool(feasible), "validation_policy_accepted": best["accepted"],
        "diagnostic_only": not best["accepted"],
    }
    return best


def select_active_policy(labels, move_scores, call_scores, positions, sessions, exposure_sessions=None, context=None):
    """Validation-only precision/coverage tradeoff, with a 2--3 signals/day target.

    Research selection is distinct from the unchanged 80% live-promotion gate.
    Maximize correct directional captures, counting timeouts as incorrect, rather
    than maximizing resolved precision by emitting almost no alerts.
    """
    quantiles = {"move": [], "call": [], "put": []}
    labels = np.asarray(labels)
    known = labels >= 0
    if not known.any():
        raise ValueError("Policy selection requires known validation outcomes")
    floors = {"move": .35, "call": .5, "put": .5}
    fixed = {"move": [.35, .4, .45, .5], "call": [.5, .55, .6], "put": [.5, .55, .6]}
    grids = {key: np.unique(np.r_[np.maximum(floors[key], np.quantile(scores, quantiles[key])), fixed[key]])
             for key, scores in [("move", move_scores), ("call", call_scores), ("put", 1 - np.asarray(call_scores))]}
    exposure = np.asarray(sessions if exposure_sessions is None else exposure_sessions)
    best, evaluated, passing = None, 0, 0
    for move, call, put, cooldown, strength in product(
            grids["move"], grids["call"], grids["put"], [12, 20], [.75, 1., 1.5, 2., 2.5, 3.]):
        policy = ConfidencePolicy(float(move), float(call), float(put), .10, cooldown, 2, 1, "price_action", strength)
        decisions = confidence_decisions(move_scores, call_scores, positions, sessions, policy, context=context)
        metrics = classification_metrics(labels[known], decisions[known], exposure[known])
        count = metrics["signal_count"]
        daily = metrics["annualized_signal_count"] / 252
        balanced = min(metrics["signal_counts"].values()) >= .15 * max(count, 1)
        coverage = 2 <= daily <= 3 and balanced
        precision = metrics["strict_directional_precision"]
        resolved = metrics["resolved_directional_precision"] or 0.
        supported = metrics["resolved_signal_count"] >= 100
        correct = precision * count
        recall = correct / max(1, np.count_nonzero(known & (labels != 2)))
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.
        # Enforce activity before ranking; a 1/1 policy cannot win this search.
        quality = supported and precision >= .5 and resolved >= .60
        accepted = bool(coverage and supported and resolved >= .8 and precision >= .55)
        # A diagnostic candidate must never displace one that meets the gates.
        key = (int(accepted), int(coverage and quality), int(coverage), int(balanced),
               -max(2 - daily, 0, daily - 3), f1, precision)
        evaluated += 1
        passing += accepted
        if best is None or key > best["selection_key"]:
            best = {"policy": asdict(policy), "metrics": metrics, "selection_key": key,
                    "accepted": accepted}
    best["search"] = {
        "profile": "active_moves", "selection_data": "validation_only",
        "quantiles": quantiles, "threshold_floors": floors, "fixed_thresholds": fixed,
        "threshold_grids": {key: grid.tolist() for key, grid in grids.items()},
        "direction_margin_grid": [.10], "cooldown_grid": [12, 20], "confirmation_grid": [1],
        "price_strength_grid": [.75, 1., 1.5, 2., 2.5, 3.], "direction_source": "causal price action with learned confidence veto",
        "reversal_cooldown_bars": 2, "candidates_evaluated": evaluated, "accepted_candidates": passing,
        "target_signals_per_session": [2, 3], "minimum_direction_share": .15,
        "minimum_resolved_directional_precision_for_live": .8, "minimum_resolved_signal_count": 100,
        "ranking": "accepted candidates first; 2-3 daily balanced signals with supported precision; coverage; directional F1 including timeouts",
        "validation_policy_accepted": best["accepted"], "diagnostic_only": not best["accepted"],
    }
    return best
