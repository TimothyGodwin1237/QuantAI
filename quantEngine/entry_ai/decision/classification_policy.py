from dataclasses import asdict, dataclass
from itertools import product
from math import prod
from tqdm.auto import tqdm

import numpy as np

from entry_ai.evaluation.classification import classification_metrics, precision_requirements, structural_requirements
from entry_ai.decision.setup_events import setup_event_mask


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
    maximum_price_strength: float | None = None
    require_trend_alignment: bool = False
    require_structural_alignment: bool = False
    block_chop_windows: bool = False
    require_setup_event: bool = False
    max_extension_from_vwap_atr: float | None = None
    max_consecutive_bars: int | None = None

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
        if self.maximum_price_strength is not None and (not np.isfinite(self.maximum_price_strength)
                or self.maximum_price_strength < self.minimum_price_strength):
            raise ValueError("Maximum price strength must be finite and at least the minimum")
        if not isinstance(self.require_trend_alignment, bool):
            raise ValueError("require_trend_alignment must be boolean")
        if self.require_trend_alignment and self.direction_source != "price_action":
            raise ValueError("Trend agreement requires a price-action policy")
        if not isinstance(self.require_structural_alignment, bool) or not isinstance(self.block_chop_windows, bool):
            raise ValueError("Structural and session filters must be boolean")
        if not isinstance(self.require_setup_event, bool):
            raise ValueError("require_setup_event must be boolean")
        if self.require_setup_event and self.direction_source != "price_action":
            raise ValueError("Setup events require price-action direction")
        if self.max_extension_from_vwap_atr is not None and (
                not np.isfinite(self.max_extension_from_vwap_atr) or self.max_extension_from_vwap_atr <= 0):
            raise ValueError("Maximum VWAP extension must be positive and finite")
        if self.max_consecutive_bars is not None and (
                isinstance(self.max_consecutive_bars, bool) or not isinstance(self.max_consecutive_bars, int)
                or self.max_consecutive_bars < 1):
            raise ValueError("Maximum consecutive bars must be a positive integer")
        if (self.max_extension_from_vwap_atr is not None or self.max_consecutive_bars is not None) and not self.require_setup_event:
            raise ValueError("Exhaustion bounds require the causal setup event filter")
        if isinstance(self.cooldown_bars, bool) or not isinstance(self.cooldown_bars, int) or self.cooldown_bars < 1:
            raise ValueError("cooldown_bars must be a positive integer")
        for value in [self.confirmation_bars, self.reversal_cooldown_bars]:
            if value is not None and (isinstance(value, bool) or not isinstance(value, int) or value < 1):
                raise ValueError("Confirmation and reversal cooldown must be positive integers")


def confidence_decisions(move_scores, call_scores, positions, sessions, policy, return_reasons=False, context=None,
                         return_trace=False):
    """Replay the selected policy, optionally exposing its actual decision gates.

    With ``return_trace=True`` return (decisions, reasons, trace), independently
    of return_reasons. Static gate masks retain overlapping vetoes. Confirmation
    and cooldown expose separate eligible/passed masks because their stateful
    checks are only applied after earlier gates pass. The funnel follows mask
    insertion order and is descriptive, not a unique causal attribution.
    """
    if not isinstance(return_trace, bool):
        raise ValueError("return_trace must be boolean")
    gate_masks = {}

    def gate(name, predicate):
        if return_trace:
            gate_masks[name] = np.asarray(predicate, dtype=bool).copy()
        return predicate

    move, call = np.asarray(move_scores), np.asarray(call_scores)
    positions, sessions = np.asarray(positions), np.asarray(sessions)
    if not (move.ndim == 1 and move.shape == call.shape == positions.shape == sessions.shape):
        raise ValueError("Scores, positions, and sessions must align")
    if not np.isfinite(move).all() or not np.isfinite(call).all() or np.any((move < 0) | (move > 1) | (call < 0) | (call > 1)):
        raise ValueError("Scores must be in [0, 1]")
    if np.any(np.diff(positions) <= 0):
        raise ValueError("Positions must increase chronologically")
    move_gate = gate("stage1_move", move >= policy.move_threshold)
    margin_gate = gate("direction_margin", np.abs(2 * call - 1) + 1e-12 >= policy.minimum_direction_margin)
    qualified = move_gate & margin_gate
    sides = np.where(call >= .5, 0, 1)
    qualified &= gate("direction_confidence", np.where(sides == 0, call >= policy.call_threshold, 1 - call >= policy.put_threshold))
    if policy.direction_source == "price_action":
        if context is None:
            raise ValueError("Price-action policy requires causal candle context")
        sides = np.asarray(context["price_action_side"])
        strength = np.asarray(context["price_action_strength"])
        if (sides.shape != move.shape or strength.shape != move.shape or not np.isfinite(strength).all()
                or not np.isin(sides, [0, 1, 2]).all()):
            raise ValueError("Price-action context must align and be finite")
        qualified = (gate("price_action_trigger", sides != 2)
            & gate("minimum_price_strength", strength >= policy.minimum_price_strength)
            & move_gate & margin_gate
            & gate("direction_confidence", np.where(sides == 0, call >= policy.call_threshold, 1 - call >= policy.put_threshold)))
        if policy.maximum_price_strength is not None:
            qualified &= gate("maximum_price_strength", strength <= policy.maximum_price_strength)
        trend_agrees = np.ones(len(move), dtype=bool)
        if policy.require_trend_alignment:
            if any(name not in context for name in ["ema_3_vs_8", "return_3m"]):
                raise ValueError("Trend context requires ema_3_vs_8 and return_3m")
            ema, momentum = (np.asarray(context[name]) for name in ["ema_3_vs_8", "return_3m"])
            if any(values.shape != move.shape or not np.isfinite(values).all() for values in [ema, momentum]):
                raise ValueError("Trend context must align and be finite")
            direction = np.where(sides == 0, 1, -1)
            trend_agrees = (direction * ema > 0) & (direction * momentum > 0)
            qualified &= gate("trend_alignment", trend_agrees)
    decisions = np.full(len(move), 2, dtype=np.int8)
    reasons = np.full(len(move), "STAGE1_BELOW_THRESHOLD", dtype=object)
    reasons[move >= policy.move_threshold] = "DIRECTION_BELOW_THRESHOLD"
    if policy.direction_source == "price_action":
        reasons[(move >= policy.move_threshold)] = "MODEL_DIRECTION_VETO"
        reasons[~trend_agrees] = "TREND_DIRECTION_CONFLICT"
        if policy.maximum_price_strength is not None:
            reasons[strength > policy.maximum_price_strength] = "PRICE_MOVEMENT_OVEREXTENDED"
        reasons[strength < policy.minimum_price_strength] = "PRICE_MOVEMENT_TOO_SMALL"
        reasons[sides == 2] = "NO_CONFIRMED_PRICE_MOVEMENT"
    if policy.require_structural_alignment:
        names = ["structural_trend_15m", "structural_vwap_15m", "structural_vwap_slope_15m"]
        if context is None or any(name not in context for name in names):
            raise ValueError("Structural policy requires completed 15-minute trend and VWAP context")
        values = [np.asarray(context[name], dtype=float) for name in names]
        if any(value.shape != move.shape for value in values):
            raise ValueError("Structural context must align with scores")
        finite = np.logical_and.reduce([np.isfinite(value) for value in values])
        sign = np.where(sides == 0, 1., -1.)
        aligned = finite & np.logical_and.reduce([sign * value > 0 for value in values])
        qualified &= gate("structural_alignment", aligned)
        reasons[~aligned] = "STRUCTURAL_15M_DIRECTION_VETO"
        reasons[~finite] = "STRUCTURAL_CONTEXT_UNAVAILABLE"
    if policy.block_chop_windows:
        if context is None or "session_minute" not in context:
            raise ValueError("Session filter requires candle-open session_minute context")
        # Stored timestamps are bar opens; inference is available at bar close.
        minute = np.asarray(context["session_minute"], dtype=float) + 1
        if minute.shape != move.shape:
            raise ValueError("Session context must align with scores")
        allowed = np.isfinite(minute) & (minute > 0) & (minute < 360) & ~((minute >= 120) & (minute < 255))
        qualified &= gate("session_window", allowed)
        reasons[~allowed] = "SESSION_WINDOW_BLOCKED"
    if policy.require_setup_event:
        if context is None:
            raise ValueError("Setup policy requires causal candle context")
        setup_output = setup_event_mask(context, minimum_strength=policy.minimum_price_strength,
                                 maximum_strength=policy.maximum_price_strength,
                                 max_extension_from_vwap_atr=policy.max_extension_from_vwap_atr,
                                 max_consecutive_bars=policy.max_consecutive_bars,
                                 return_components=return_trace)
        if return_trace:
            setup, components = setup_output
            for name, predicate in components.items():
                gate("setup." + name, predicate)
        else:
            setup = setup_output
        if setup.shape != move.shape:
            raise ValueError("Setup context must align with scores")
        qualified &= gate("structural_setup", setup)
        reasons[~setup] = "NOT_STRUCTURAL_SETUP"
    last_position, last_session, last_side = -policy.cooldown_bars, None, None
    streak = 0
    confirmation_passed = np.zeros(len(move), dtype=bool) if return_trace else None
    cooldown_passed = np.zeros(len(move), dtype=bool) if return_trace else None
    for i in np.flatnonzero(qualified):
        contiguous = i > 0 and sessions[i] == sessions[i-1] and positions[i] == positions[i-1] + 1
        streak = streak + 1 if contiguous and qualified[i-1] and sides[i] == sides[i-1] else 1
        if streak < policy.confirmation_bars:
            reasons[i] = "AWAITING_DIRECTION_CONFIRMATION"
            continue
        if return_trace:
            confirmation_passed[i] = True
        reverse = last_side is not None and sides[i] != last_side
        cooldown = (policy.reversal_cooldown_bars if reverse and policy.reversal_cooldown_bars is not None
                    else policy.cooldown_bars)
        if sessions[i] == last_session and positions[i] - last_position < cooldown:
            reasons[i] = "REVERSAL_COOLDOWN" if reverse else "SAME_DIRECTION_COOLDOWN"
            continue
        decisions[i] = sides[i]
        if return_trace:
            cooldown_passed[i] = True
        reasons[i] = "REVERSAL_SIGNAL" if reverse and sessions[i] == last_session else "SIGNAL"
        if policy.direction_source == "price_action":
            reasons[i] = "PRICE_ACTION_" + reasons[i]
        last_position, last_session, last_side = positions[i], sessions[i], sides[i]
    if return_trace:
        remaining = np.ones(len(move), dtype=bool)
        funnel = [{"gate": "input", "remaining": len(move), "removed": 0}]
        for name, predicate in gate_masks.items():
            before = int(remaining.sum())
            remaining &= predicate
            funnel.append({"gate": name, "remaining": int(remaining.sum()), "removed": before - int(remaining.sum())})
        if not np.array_equal(remaining, qualified):
            raise AssertionError("Trace gates differ from actual qualified predictions")
        before = int(remaining.sum())
        for name, predicate in (("confirmation", confirmation_passed), ("cooldown", cooldown_passed)):
            count = int(predicate.sum())
            funnel.append({"gate": name, "remaining": count, "removed": before - count})
            before = count
        trace = {"raw_qualified_decisions": np.where(qualified, sides, 2).astype(np.int8),
            "raw_qualified_mask": qualified.copy(), "gate_masks": gate_masks,
            "ordered_funnel": funnel,
            "confirmation": {"eligible": qualified.copy(), "passed": confirmation_passed},
            "cooldown": {"eligible": confirmation_passed.copy(), "passed": cooldown_passed},
            "funnel_scope": "Ordered accounting of the same production predicates; overlapping static vetoes remain available in gate_masks. Stateful checks only apply where eligible is true."}
        return decisions, reasons, trace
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
    if profile == "precision_first":
        return select_precision_policy(labels, move_scores, call_scores, positions, sessions, exposure_sessions, context)
    if profile == "structural_sniper":
        return select_structural_policy(labels, move_scores, call_scores, positions, sessions,
                                        cooldown_bars, exposure_sessions, context)
    if profile == "setup_sniper":
        return select_setup_policy(labels, move_scores, call_scores, positions, sessions,
                                  cooldown_bars, exposure_sessions, context)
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


def wilson_lower(precision, count):
    if not count:
        return 0.
    z = 1.96
    return float((precision + z*z/(2*count) - z*np.sqrt(
        precision*(1-precision)/count + z*z/(4*count*count))) / (1 + z*z/count))


def precision_selection_key(metrics):
    """Rank reliable correct/all precision; no reward for a daily quota."""
    accepted = all(precision_requirements(metrics).values())
    side_bounds = [wilson_lower(metrics["per_class"][side]["precision"], metrics["signal_counts"][side])
                   for side in ["CALL", "PUT"]]
    count = metrics["signal_count"]
    strict = metrics["strict_directional_precision"]
    return (int(accepted), min(side_bounds), wilson_lower(strict, count), strict,
            min(metrics["signal_counts"].values()), count)


def structural_selection_key(metrics):
    accepted = all(structural_requirements(metrics).values())
    resolved = metrics["resolved_signal_count"]
    strict = metrics["strict_directional_precision"]
    directional = metrics["resolved_directional_precision"] or 0.
    supported = resolved >= 30 and min(metrics["signal_counts"].values()) >= 10
    strict_bound = wilson_lower(strict, metrics["signal_count"])
    directional_bound = wilson_lower(directional, resolved)
    return (int(accepted), int(supported), min(strict_bound / .55, directional_bound / .80),
            directional_bound, strict_bound, min(metrics["signal_counts"].values()))


def select_structural_policy(labels, move_scores, call_scores, positions, sessions, cooldown_bars,
                             exposure_sessions=None, context=None):
    """Validation-only confidence tails with immutable causal structural vetoes.

    Quantiles are score cutoffs, not probability calibration. Future labels are
    used to rank policies only, never to determine which bars may emit signals.
    Failed searches return a diagnostic policy and explicitly reject deployment.
    """
    labels, move_scores, call_scores = map(np.asarray, (labels, move_scores, call_scores))
    known = labels >= 0
    if not known.any():
        raise ValueError("Policy selection requires known validation outcomes")
    if context is None or "price_action_strength" not in context:
        raise ValueError("Structural policy search requires causal candle context")
    exposure = np.asarray(sessions if exposure_sessions is None else exposure_sessions)
    quantiles = {"move": [.90, .95, .97, .99], "call": [.95, .97, .99], "put": [.95, .97, .99]}
    fixed = {"move": [.55, .65], "call": [.55, .65], "put": [.55, .65]}
    floors = {"move": .55, "call": .55, "put": .55}
    grids = {name: np.unique(np.r_[np.maximum(floors[name], np.quantile(scores, quantiles[name])), fixed[name]])
             for name, scores in [("move", move_scores), ("call", call_scores), ("put", 1 - call_scores)]}
    strengths = np.asarray(context["price_action_strength"], dtype=float)
    strengths = strengths[np.isfinite(strengths) & (strengths > 0)]
    strength_quantiles = [.95, .99]
    strength_grid = np.unique(np.r_[[.75, 1.5, 2.5], np.quantile(strengths, strength_quantiles) if len(strengths) else []])
    margin_quantiles = [.95, .99]
    margins = np.unique(np.r_[[.10, .25, .40], np.maximum(.10,
                        np.quantile(np.abs(2 * call_scores - 1), margin_quantiles))]).tolist()
    best, passing, supported, evaluated = None, 0, 0, 0
    for move, call, put, margin, strength in product(grids["move"], grids["call"], grids["put"], margins, strength_grid):
        policy = ConfidencePolicy(float(move), float(call), float(put), float(margin), cooldown_bars,
                                  direction_source="price_action", minimum_price_strength=float(strength),
                                  require_structural_alignment=True, block_chop_windows=True)
        decisions = confidence_decisions(move_scores, call_scores, positions, sessions, policy, context=context)
        metrics = classification_metrics(labels[known], decisions[known], exposure[known])
        accepted = all(structural_requirements(metrics).values())
        key = structural_selection_key(metrics)
        evaluated += 1
        passing += accepted
        supported += bool(key[1])
        if best is None or key > best["selection_key"]:
            best = {"policy": asdict(policy), "metrics": metrics, "selection_key": key, "accepted": bool(accepted)}
    best["search"] = {
        "profile": "structural_sniper", "selection_data": "validation_only",
        "quantiles": quantiles, "threshold_floors": floors, "fixed_thresholds": fixed,
        "threshold_grids": {name: grid.tolist() for name, grid in grids.items()},
        "direction_margin_grid": margins, "price_strength_grid": strength_grid.tolist(),
        "direction_margin_quantiles": margin_quantiles,
        "price_strength_quantiles": strength_quantiles, "cooldown_grid": [cooldown_bars],
        "require_structural_alignment": True, "block_chop_windows": True,
        "structural_rule": "price action and model agree; signed completed-15m EMA trend, VWAP distance and VWAP slope all agree",
        "blocked_ist_decision_windows": ["11:15 inclusive to 13:30 exclusive", "15:15 and later"],
        "decision_time": "one-minute candle open timestamp plus one minute",
        "minimum_strict_directional_precision": .55, "minimum_resolved_directional_precision": .80,
        "minimum_resolved_signal_count": 30, "minimum_signals_per_direction": 10,
        "target_signals_per_session": None, "daily_minimum": None,
        "candidates_evaluated": evaluated, "accepted_candidates": passing,
        "supported_candidates": supported, "validation_policy_accepted": best["accepted"],
        "ranking": "accepted; minimum sample support; weaker normalized Wilson precision bound; resolved bound; strict bound; direction support",
        "diagnostic_only": not best["accepted"],
    }
    return best


def select_setup_policy(labels, move_scores, call_scores, positions, sessions, cooldown_bars,
                        exposure_sessions=None, context=None):
    """Rank confidence *within setups*, never across the non-setup population.

    A causal setup mask defines score quantiles before looking at validation
    labels. Unknown-outcome rows remain in the emission/cooldown timeline.
    Search is bounded and deterministic; neither test labels nor test scores
    participate. No policy can relax the setup rule or the acceptance gates.
    """
    labels, move_scores, call_scores, positions, sessions = map(
        np.asarray, (labels, move_scores, call_scores, positions, sessions))
    if labels.ndim != 1 or any(values.shape != labels.shape for values in
                               (move_scores, call_scores, positions, sessions)):
        raise ValueError("Policy selection arrays must align")
    known = labels >= 0
    if not known.any():
        raise ValueError("Policy selection requires known validation outcomes")
    if context is None:
        raise ValueError("Setup policy search requires causal candle context")
    minimum_setup_strength = .75
    setup_rule = {"minimum_strength": minimum_setup_strength,
                  "max_extension_from_vwap_atr": 6., "max_consecutive_bars": 6}
    setup = setup_event_mask(context, **setup_rule)
    if setup.shape != labels.shape:
        raise ValueError("Setup context must align with scores")
    if not setup.any():
        raise ValueError("Validation has no eligible structural setups")
    exposure = np.asarray(sessions if exposure_sessions is None else exposure_sessions)
    if exposure.shape != labels.shape:
        raise ValueError("Exposure sessions must align with scores")
    quantiles = {"move": [.90, .95, .97, .99],
                 "call": [.90, .95, .97, .99, .995], "put": [.90, .95, .97, .99, .995]}
    floors = {name: .55 for name in quantiles}
    fixed = {name: [.55] for name in quantiles}
    sides = np.asarray(context["price_action_side"])
    populations = {"move": move_scores[setup], "call": call_scores[setup & (sides == 0)],
                   "put": 1 - call_scores[setup & (sides == 1)]}
    if any(not len(values) for values in populations.values()):
        raise ValueError("Validation needs both bullish and bearish structural setups")
    if any(not np.isfinite(values).all() or np.any((values < 0) | (values > 1))
           for values in populations.values()):
        raise ValueError("Setup scores must be finite probabilities")
    grids = {name: np.unique(np.r_[np.maximum(floors[name], np.quantile(values, quantiles[name])), fixed[name]])
             for name, values in populations.items()}
    margins, strengths, maxima, confirmations = [.10, .25, .40], [.75, 1.5], [3., 5.], [1, 2]
    # Predeclared bounded combinations avoid a huge, mostly redundant Cartesian
    # search. Every profile is at least as strict as the fitting distribution.
    structural_profiles = [
        (.75, 5., 6., 6, 1), (.75, 3., 3., 3, 1),
        (1.5, 3., 6., 6, 1), (1.5, 5., 3., 6, 1),
        (.75, 5., 6., 6, 2), (.75, 3., 3., 3, 2),
    ]
    # Non-setups are an unconditional veto for every grid member. Compress only
    # their inference work, retaining original positions so removed bars break
    # confirmation streaks and still count toward chronological cooldown.
    context_setup = {name: np.asarray(values)[setup] for name, values in context.items()}
    subset = (move_scores[setup], call_scores[setup], positions[setup], sessions[setup])
    decisions = np.full(len(labels), 2, dtype=np.int8)
    known_labels = labels[known]
    # Metrics use only session cardinality. Encode once so each candidate does
    # not sort tens of thousands of timestamp strings merely to count days.
    _, exposure_codes = np.unique(exposure[known], return_inverse=True)
    metric_cache = {}
    best, evaluated, passing, supported = None, 0, 0, 0
    search_grid = (grids["move"], grids["call"], grids["put"], margins, structural_profiles)
    for move, call, put, margin, structural in tqdm(product(*search_grid),
            total=prod(len(values) for values in search_grid), desc="Policy search", unit="policy",
            leave=False, dynamic_ncols=True, disable=None):
        strength, maximum, extension, consecutive, confirmation = structural
        policy = ConfidencePolicy(float(move), float(call), float(put), float(margin), cooldown_bars,
                                  confirmation_bars=confirmation, direction_source="price_action",
                                  minimum_price_strength=strength, maximum_price_strength=maximum,
                                  require_structural_alignment=True, block_chop_windows=True,
                                  require_setup_event=True, max_extension_from_vwap_atr=extension,
                                  max_consecutive_bars=consecutive)
        setup_decisions = confidence_decisions(*subset, policy, context=context_setup)
        signature = setup_decisions.tobytes()
        metrics = metric_cache.get(signature)
        if metrics is None:
            decisions[setup] = setup_decisions
            metrics = classification_metrics(known_labels, decisions[known], exposure_codes)
            metric_cache[signature] = metrics
        accepted = all(structural_requirements(metrics).values())
        key = structural_selection_key(metrics)
        evaluated += 1
        passing += accepted
        supported += bool(key[1])
        if best is None or key > best["selection_key"]:
            best = {"policy": asdict(policy), "metrics": metrics, "selection_key": key, "accepted": bool(accepted)}
    best["search"] = {
        "profile": "setup_sniper", "selection_data": "validation_only",
        "quantile_population": "causal_setup_events_including_unknown_outcomes",
        "quantile_population_count": int(setup.sum()), "minimum_setup_strength": minimum_setup_strength,
        "quantile_setup_rule": setup_rule,
        "directional_quantile_populations": "CALL: bullish setups; PUT: bearish setups; no outcome filtering",
        "quantile_population_counts": {name: len(values) for name, values in populations.items()},
        "quantiles": quantiles, "threshold_floors": floors, "fixed_thresholds": fixed,
        "threshold_grids": {name: grid.tolist() for name, grid in grids.items()},
        "direction_margin_grid": margins, "price_strength_grid": strengths,
        "maximum_price_strength_grid": maxima, "confirmation_grid": confirmations,
        "max_extension_from_vwap_atr_grid": [3., 6.], "max_consecutive_bars_grid": [3, 6],
        "structural_profiles": [list(values) for values in structural_profiles],
        "cooldown_grid": [cooldown_bars], "require_setup_event": True,
        "require_structural_alignment": True, "block_chop_windows": True,
        "structural_rule": "price action and model agree; signed completed-5m and 15m EMA trends, 15m VWAP distance and slope all agree",
        "blocked_ist_decision_windows": ["11:15 inclusive to 13:30 exclusive", "15:15 and later"],
        "decision_time": "one-minute candle open timestamp plus one minute",
        "minimum_strict_directional_precision": .55, "minimum_resolved_directional_precision": .80,
        "minimum_resolved_signal_count": 30, "minimum_signals_per_direction": 10,
        "target_signals_per_session": None, "daily_minimum": None,
        "candidates_evaluated": evaluated, "accepted_candidates": passing,
        "unique_decision_timelines": len(metric_cache),
        "supported_candidates": supported, "validation_policy_accepted": best["accepted"],
        "ranking": "accepted; minimum sample support; weaker normalized Wilson precision bound; resolved bound; strict bound; direction support",
        "diagnostic_only": not best["accepted"],
    }
    return best


def select_precision_policy(labels, move_scores, call_scores, positions, sessions, exposure_sessions=None, context=None):
    """Freeze a stricter validation-only policy; rejected policies stay diagnostic.

    All decisions use the full observable timeline. Unknown future outcomes do
    not change cooldown. Timeouts are failures for the 8-in-10 precision target.
    """
    labels = np.asarray(labels)
    known = labels >= 0
    if not known.any():
        raise ValueError("Policy selection requires known validation outcomes")
    exposure = np.asarray(sessions if exposure_sessions is None else exposure_sessions)
    grids = {"move": [.55, .65, .75], "call": [.60, .65, .70, .75], "put": [.60, .65, .70, .75]}
    best, passing, evaluated = None, 0, 0
    for move, call, put, strength, maximum, confirmation in product(
            grids["move"], grids["call"], grids["put"], [.75, 1.5], [3., 5.], [1, 2]):
        policy = ConfidencePolicy(move, call, put, .20, 20, 3, confirmation,
                                  "price_action", strength, maximum, True)
        decisions = confidence_decisions(move_scores, call_scores, positions, sessions, policy, context=context)
        metrics = classification_metrics(labels[known], decisions[known], exposure[known])
        accepted = all(precision_requirements(metrics).values())
        key = precision_selection_key(metrics)
        evaluated += 1
        passing += accepted
        if best is None or key > best["selection_key"]:
            best = {"policy": asdict(policy), "metrics": metrics, "selection_key": key, "accepted": bool(accepted)}
    best["search"] = {
        "profile": "precision_first", "selection_data": "validation_only",
        "quantiles": {name: [] for name in grids},
        "threshold_floors": {name: min(values) for name, values in grids.items()},
        "fixed_thresholds": grids, "threshold_grids": grids,
        "direction_margin_grid": [.20], "cooldown_grid": [20], "confirmation_grid": [1, 2],
        "price_strength_grid": [.75, 1.5], "maximum_price_strength_grid": [3., 5.],
        "require_trend_alignment": True, "reversal_cooldown_bars": 3,
        "direction_source": "confirmed price action agreeing with model direction and short trend",
        "target_signals_per_session": None, "daily_minimum": None,
        "minimum_strict_directional_precision": .80, "minimum_resolved_directional_precision": .80,
        "minimum_precision_per_direction": .80, "minimum_signals_per_direction": 30,
        "candidates_evaluated": evaluated, "accepted_candidates": passing,
        "ranking": "accepted first; worst-direction Wilson lower bound; all-signal Wilson lower bound; strict precision; sample support; no daily quota",
        "validation_policy_accepted": best["accepted"], "diagnostic_only": not best["accepted"],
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
