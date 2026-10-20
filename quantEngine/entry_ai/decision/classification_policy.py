from dataclasses import asdict, dataclass
from itertools import product

import numpy as np

from entry_ai.evaluation.classification import classification_metrics


@dataclass(frozen=True)
class ConfidencePolicy:
    move_threshold: float
    call_threshold: float
    put_threshold: float
    minimum_direction_margin: float = .15
    cooldown_bars: int = 20

    def __post_init__(self):
        values = [self.move_threshold, self.call_threshold, self.put_threshold,
                  self.minimum_direction_margin]
        if not np.isfinite(values).all() or any(not 0 <= x <= 1 for x in values):
            raise ValueError("Confidence cutoffs must be finite and in [0, 1]")
        if min(values[:3]) < .5 or self.minimum_direction_margin < .15:
            raise ValueError("Require majority confidence and at least 0.15 direction margin")
        if isinstance(self.cooldown_bars, bool) or not isinstance(self.cooldown_bars, int) or self.cooldown_bars < 1:
            raise ValueError("cooldown_bars must be a positive integer")


def confidence_decisions(move_scores, call_scores, positions, sessions, policy):
    move, call = np.asarray(move_scores), np.asarray(call_scores)
    positions, sessions = np.asarray(positions), np.asarray(sessions)
    if not (move.ndim == 1 and move.shape == call.shape == positions.shape == sessions.shape):
        raise ValueError("Scores, positions, and sessions must align")
    if not np.isfinite(move).all() or not np.isfinite(call).all() or np.any((move < 0) | (move > 1) | (call < 0) | (call > 1)):
        raise ValueError("Scores must be in [0, 1]")
    if np.any(np.diff(positions) <= 0):
        raise ValueError("Positions must increase chronologically")
    qualified = (move >= policy.move_threshold) & (np.abs(2 * call - 1) >= policy.minimum_direction_margin)
    sides = np.where(call >= .5, 0, 1)
    qualified &= np.where(sides == 0, call >= policy.call_threshold, 1 - call >= policy.put_threshold)
    decisions = np.full(len(move), 2, dtype=np.int8)
    last_position, last_session = -policy.cooldown_bars, None
    for i in np.flatnonzero(qualified):
        if sessions[i] != last_session or positions[i] - last_position >= policy.cooldown_bars:
            decisions[i] = sides[i]
            last_position, last_session = positions[i], sessions[i]
    return decisions


def coverage_ok(metrics):
    n = metrics["signal_count"]
    return bool(150 <= n <= 300 and min(metrics["signal_counts"].values()) >= .25 * n)


def validation_buffer_ok(metrics):
    return coverage_ok(metrics) and metrics["signal_count"] >= 200 and metrics["resolved_signal_count"] >= 45


def selection_key(metrics):
    """Validation-only buffers, then directional precision with sampling support."""
    n = metrics["signal_count"]
    resolved = metrics["resolved_signal_count"]
    p = metrics["resolved_directional_precision"] or 0.
    z = 1.96
    lower = ((p + z * z / (2 * resolved) - z * np.sqrt(p * (1 - p) / resolved + z * z / (4 * resolved * resolved)))
             / (1 + z * z / resolved)) if resolved else 0.
    share = min(metrics["signal_counts"].values()) / n if n else 0.
    deviation = max(200 - n, 0, n - 300) / 200 + max(.25 - share, 0) * 4 + max(45 - resolved, 0) / 45
    buffered = validation_buffer_ok(metrics)
    passes = buffered and metrics["accuracy"] >= .8 and p >= .7
    quality = lower + .05 * metrics["strict_directional_precision"] - .10 * abs(n - 250) / 50
    return (int(passes), int(buffered), -deviation, quality, resolved)


def select_confidence_policy(labels, move_scores, call_scores, positions, sessions, cooldown_bars):
    quantiles = [.50, .65, .75, .80, .85, .90, .925, .95, .96, .97, .98, .99]
    fixed = {"move": [.55, .555, .575, .60], "call": [.625, .65, .66, .675, .70],
             "put": [.625, .65, .66, .675, .70]}
    move_grid = np.unique(np.r_[np.maximum(.5, np.quantile(move_scores, quantiles)), fixed["move"]])
    call_grid = np.unique(np.r_[np.maximum(.575, np.quantile(call_scores, quantiles)), fixed["call"]])
    put_grid = np.unique(np.r_[np.maximum(.575, np.quantile(1 - call_scores, quantiles)), fixed["put"]])
    best, evaluated, feasible, buffered, passing = None, 0, 0, 0, 0
    for thresholds in product(move_grid, call_grid, put_grid):
        policy = ConfidencePolicy(*map(float, thresholds), cooldown_bars=cooldown_bars)
        decisions = confidence_decisions(move_scores, call_scores, positions, sessions, policy)
        metrics = classification_metrics(labels, decisions)
        key = selection_key(metrics)
        evaluated += 1
        feasible += coverage_ok(metrics)
        buffered += validation_buffer_ok(metrics)
        passing += key[0]
        if best is None or key > best["selection_key"]:
            best = {"policy": asdict(policy), "metrics": metrics, "selection_key": key}
    best["search"] = {
        "selection_data": "validation_only", "quantiles": quantiles,
        "fixed_thresholds": fixed,
        "candidates_evaluated": evaluated, "coverage_feasible_candidates": feasible,
        "buffer_feasible_candidates": buffered, "passing_buffered_candidates": passing,
        "threshold_grids": {"move": move_grid.tolist(), "call": call_grid.tolist(), "put": put_grid.tolist()},
        "minimum_signal_count": 150, "maximum_signal_count": 300, "minimum_direction_share": .25,
        "minimum_validation_signal_count": 200, "minimum_validation_resolved_signal_count": 45,
        "preferred_validation_signal_count": 250,
        "minimum_direction_margin": .15,
        "ranking": "buffered accuracy/precision pass; validation buffers; deficit; resolved precision Wilson bound + "
                   "0.05 strict precision - 0.10 distance from 250 signals / 50",
        "coverage_constraint_satisfied": bool(feasible),
        "validation_buffers_satisfied": bool(best["metrics"]["signal_count"] >= 200
                                             and validation_buffer_ok(best["metrics"])),
    }
    return best
