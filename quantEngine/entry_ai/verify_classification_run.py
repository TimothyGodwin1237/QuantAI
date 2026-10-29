"""Rebuild supervision and decisions independently of the training evaluator."""
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path[0] = str(Path(__file__).resolve().parents[1])

import json

import numpy as np
import pandas as pd
from tqdm.auto import tqdm
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import classification_report, confusion_matrix, roc_auc_score, average_precision_score, brier_score_loss, log_loss

from entry_ai.artifacts import ROOT, digest, save_json
from entry_ai.config.training_config import TrainingConfig
from entry_ai.data.historical import prepare
from entry_ai.features.classification import MOVE_FEATURES, DIRECTION_FEATURES
from entry_ai.labeling.breakout import BreakoutConfig
from entry_ai.training.classifiers import EntryClassifiers
from entry_ai.trading_calendar import FEATURE_PIPELINE_VERSION, trading_dates


def independent_setup_mask(frame, rule):
    """Scalar audit of observable setup eligibility; never consumes labels."""
    names = ["price_action_side", "price_action_strength", "structural_trend_5m",
             "structural_trend_15m", "structural_vwap_15m", "structural_vwap_slope_15m", "session_minute"]
    if any(name not in frame for name in names):
        raise ValueError("Setup audit requires causal structural and session context")
    arrays = {name: np.asarray(frame[name]) for name in names}
    size = len(arrays[names[0]])
    if any(values.shape != (size,) for values in arrays.values()):
        raise ValueError("Setup context must have aligned one-dimensional arrays")
    minimum, maximum = rule.get("minimum_strength", .75), rule.get("maximum_strength")
    exhaustion = [("vwap_atr", rule.get("max_extension_from_vwap_atr")),
                  ("candle_streak_signed", rule.get("max_consecutive_bars"))]
    for name, bound in exhaustion:
        if bound is not None:
            if not np.isfinite(bound) or bound <= 0 or name not in frame:
                raise ValueError("Invalid or missing setup exhaustion context")
            arrays[name] = np.asarray(frame[name], float)
            if arrays[name].shape != (size,):
                raise ValueError("Setup exhaustion context must align")
    if not np.isfinite(minimum) or minimum <= 0 or (maximum is not None and (
            not np.isfinite(maximum) or maximum < minimum)):
        raise ValueError("Invalid setup strength bounds")
    result = np.zeros(size, dtype=bool)
    for i in range(size):
        side, strength = arrays["price_action_side"][i], arrays["price_action_strength"][i]
        if side not in [0, 1] or not np.isfinite(strength) or strength < minimum:
            continue
        if maximum is not None and strength > maximum:
            continue
        if any(bound is not None and (not np.isfinite(arrays[name][i]) or abs(arrays[name][i]) > bound)
               for name, bound in exhaustion):
            continue
        minute = arrays["session_minute"][i] + 1
        if not np.isfinite(minute) or minute <= 0 or minute >= 360 or 120 <= minute < 255:
            continue
        sign = 1 if side == 0 else -1
        values = [arrays[name][i] for name in names[2:6]]
        if all(np.isfinite(value) and sign * value > 0 for value in values):
            result[i] = True
    return result


def independent_model_scope(models, frame):
    rule = getattr(models, "setup_rule", None)
    if rule is not None:
        return independent_setup_mask(frame, rule)
    return (frame.price_action_side.to_numpy() != 2 if models.trigger_conditioned
            else np.ones(len(frame), dtype=bool))


def independent_labels(frame, sessions, positions, config):
    close, high, low, atr = (frame[name].to_numpy(float) for name in ["close", "high", "low", "atr_pct"])
    time = pd.to_datetime(frame.timestamp, utc=True).dt.as_unit("ns").astype("int64").to_numpy()
    groups = np.asarray(sessions)
    labels = np.full(len(positions), -1, dtype=int)
    for k, i in enumerate(tqdm(positions, desc="Verifying labels", unit="row", leave=False,
                               dynamic_ncols=True, disable=None if len(positions) >= 10000 else True)):
        left, right = i - config.lookback + 1, i + config.horizon
        if left < 0 or right >= len(frame):
            continue
        if groups[left] != groups[i] or groups[right] != groups[i]:
            continue
        if not np.all(np.diff(time[left:right + 1]) == 60_000_000_000):
            continue
        if not (np.isfinite(close[left:right + 1]).all() and np.isfinite(high[left:i + 1]).all()
                and np.isfinite(low[left:i + 1]).all() and np.isfinite(atr[i]) and atr[i] > 0 and close[i] > 0):
            continue
        change = close[right] - close[i]
        path = np.abs(np.diff(close[i:right + 1])).sum()
        efficient = path > 0 and abs(change) / path >= config.minimum_efficiency
        size = max(config.minimum_move, atr[i] * config.atr_multiple)
        labels[k] = 2
        if config.outcome == "first_passage":
            for future_close in close[i + 1:right + 1]:
                change_fraction = future_close / close[i] - 1
                if change_fraction >= size:
                    labels[k] = 0
                    break
                if change_fraction <= -size:
                    labels[k] = 1
                    break
            continue
        if efficient and change / close[i] >= size and close[right] > high[left:i + 1].max():
            labels[k] = 0
        elif efficient and change / close[i] <= -size and close[right] < low[left:i + 1].min():
            labels[k] = 1
    return labels


def independent_decisions(move, call, positions, sessions, policy, context=None):
    sessions, positions = np.asarray(sessions), np.asarray(positions)
    result = np.full(len(move), 2, dtype=int)
    last_session, last_position, last_side = None, -1, None
    previous_qualified, previous_side, streak = -2, None, 0
    setup_scope = (independent_setup_mask(context, {
        "minimum_strength": policy["minimum_price_strength"],
        "maximum_strength": policy.get("maximum_price_strength"),
        "max_extension_from_vwap_atr": policy.get("max_extension_from_vwap_atr"),
        "max_consecutive_bars": policy.get("max_consecutive_bars")})
        if policy.get("require_setup_event", False) else np.ones(len(move), dtype=bool))
    price_action = policy.get("direction_source") == "price_action"
    structural_columns = ["structural_trend_15m", "structural_vwap_15m", "structural_vwap_slope_15m"]
    required = structural_columns if policy.get("require_structural_alignment", False) else []
    if policy.get("block_chop_windows", False):
        required = required + ["session_minute"]
    if required:
        if context is None or any(name not in context for name in required):
            raise ValueError("Structural/session veto requires causal context")
        if any(np.asarray(context[name]).shape != np.asarray(move).shape for name in required):
            raise ValueError("Structural/session context must align")
    if price_action and policy.get("require_trend_alignment", False):
        if context is None or any(name not in context for name in ["ema_3_vs_8", "return_3m"]):
            raise ValueError("Trend alignment requires EMA and momentum context")
        for name in ["ema_3_vs_8", "return_3m"]:
            values = np.asarray(context[name], float)
            if values.shape != np.asarray(move).shape or not np.isfinite(values).all():
                raise ValueError("Trend context must align and be finite")
    for i, (m, c, position, session) in enumerate(zip(move, call, positions, sessions)):
        if not setup_scope[i]:
            continue
        if m < policy["move_threshold"]:
            continue
        if abs(c - (1 - c)) + 1e-12 < policy["minimum_direction_margin"]:
            continue
        if price_action:
            side = int(np.asarray(context["price_action_side"])[i])
            strength = float(np.asarray(context["price_action_strength"])[i])
            if not np.isfinite(strength):
                raise ValueError("Price-action context must be finite")
            if side == 2 or strength < policy["minimum_price_strength"]:
                continue
            maximum = policy.get("maximum_price_strength")
            if maximum is not None and strength > maximum:
                continue
            if policy.get("require_trend_alignment", False):
                ema = float(np.asarray(context["ema_3_vs_8"])[i])
                momentum = float(np.asarray(context["return_3m"])[i])
                if not np.isfinite([ema, momentum]).all():
                    raise ValueError("Trend context must be finite")
                direction = 1 if side == 0 else -1
                if direction * ema <= 0 or direction * momentum <= 0:
                    continue
        else:
            side = 0 if c >= .5 else 1
        if policy.get("require_structural_alignment", False):
            signed_values = np.array([context[name].iloc[i] if hasattr(context[name], "iloc")
                                      else context[name][i] for name in structural_columns], dtype=float)
            direction = 1 if side == 0 else -1
            if not np.isfinite(signed_values).all() or not np.all(direction * signed_values > 0):
                continue
        if policy.get("block_chop_windows", False):
            # Timestamp denotes candle open; its close becomes actionable one minute later.
            close_minute = float(np.asarray(context["session_minute"])[i]) + 1
            if not np.isfinite(close_minute) or close_minute <= 0 or 120 <= close_minute < 255 or close_minute >= 360:
                continue
        confidence = c if side == 0 else 1 - c
        if confidence < policy["call_threshold" if side == 0 else "put_threshold"]:
            continue
        if (i == previous_qualified + 1 and i > 0 and sessions[i] == sessions[i-1]
                and position == positions[i-1] + 1 and side == previous_side):
            streak += 1
        else:
            streak = 1
        previous_qualified, previous_side = i, side
        if streak < policy.get("confirmation_bars", 1):
            continue
        cooldown = policy["cooldown_bars"]
        if last_side is not None and side != last_side and policy.get("reversal_cooldown_bars") is not None:
            cooldown = policy["reversal_cooldown_bars"]
        if session == last_session and position - last_position < cooldown:
            continue
        result[i] = side
        last_session, last_position, last_side = session, position, side
    return result


def independent_metrics(y, predictions, sessions=None):
    cm = confusion_matrix(y, predictions, labels=[0, 1, 2])
    report = classification_report(y, predictions, labels=[0, 1, 2], output_dict=True, zero_division=0)
    signals = predictions != 2
    correct = int(np.sum(signals & (y == predictions)))
    opposite = int(np.sum(signals & (y != 2) & (y != predictions)))
    n, resolved = int(signals.sum()), correct + opposite
    days = len(set(sessions)) if sessions is not None else None
    return {
        "rows": len(y), "accuracy": float(np.mean(y == predictions)),
        "macro_f1": report["macro avg"]["f1-score"],
        "macro_precision": report["macro avg"]["precision"], "macro_recall": report["macro avg"]["recall"],
        "signal_count": n, "signal_rate": n / len(y),
        "signal_counts": {"CALL": int(np.sum(predictions == 0)), "PUT": int(np.sum(predictions == 1))},
        "strict_directional_precision": correct / n if n else 0.,
        "resolved_directional_precision": correct / resolved if resolved else None,
        "resolved_signal_count": resolved, "opposite_direction_error_rate": opposite / n if n else 0.,
        "trading_session_count": days, "annualized_signal_count": n * 252 / days if days else None,
        "no_trade_label_signal_count": int(np.sum(signals & (y == 2))),
        "no_trade_baseline": float(np.mean(y == 2)), "confusion_matrix": cm.tolist(),
        "label_distribution": {name: float(np.mean(y == i)) for i, name in enumerate(["CALL", "PUT", "NO_TRADE"])},
        "per_class": {name: {"precision": report[str(i)]["precision"], "recall": report[str(i)]["recall"],
                             "f1": report[str(i)]["f1-score"], "support": int(report[str(i)]["support"]),
                             "predicted_count": int(np.sum(predictions == i))}
                      for i, name in enumerate(["CALL", "PUT", "NO_TRADE"])},
    }


def independent_binary(y, scores, names):
    predictions = (scores >= .5).astype(int)
    cm = confusion_matrix(y, predictions, labels=[0, 1])
    report = classification_report(y, predictions, labels=[0, 1], output_dict=True, zero_division=0)
    both = len(np.unique(y)) == 2
    return {
        "rows": len(y), "accuracy": float(np.mean(y == predictions)),
        "balanced_accuracy": float(np.mean([report[str(i)]["recall"] for i in [0, 1]])),
        "majority_baseline": float(max(np.mean(y == 0), np.mean(y == 1))),
        "confusion_matrix": cm.tolist(), "roc_auc": float(roc_auc_score(y, scores)) if both else None,
        "average_precision": float(average_precision_score(y, scores)) if both else None,
        "per_class": {name: {"precision": report[str(i)]["precision"], "recall": report[str(i)]["recall"],
                             "f1": report[str(i)]["f1-score"], "support": int(report[str(i)]["support"])}
                      for i, name in enumerate(names)},
    }


def independent_setup_relative_features(frame):
    """Reconstruct continuation coordinates without calling feature generation."""
    source_names = ["price_action_side", "atr_pct", "return_3m", "return_15m", "return_60m",
        "signed_body_atr", "wick_pressure_atr", "close_location_signed", "vwap_atr",
        "structural_trend_15m", "structural_slope_15m", "structural_vwap_slope_15m",
        "body_dominance_5m", "fresh_breakout_signed", "opening_high_atr", "opening_low_atr", "pdh_atr", "pdl_atr"]
    arrays = {key: frame[key].to_numpy(float) for key in source_names}
    side = arrays["price_action_side"]
    valid = np.isfinite(frame[source_names].to_numpy(float)).all(axis=1) & np.isin(side, [0, 1, 2])
    sign = np.select([side == 0, side == 1], [1., -1.], default=0.)
    def ratio(numerator, denominator):
        return np.divide(numerator, denominator, out=np.zeros(len(frame)), where=denominator > 0)
    data = {}
    for period in (3, 15, 60):
        data[f"relative_velocity_{period}m"] = sign * ratio(arrays[f"return_{period}m"], arrays["atr_pct"] * period)
    data["relative_acceleration_3_vs_15"] = data["relative_velocity_3m"] - data["relative_velocity_15m"]
    for name, source in zip(["relative_body_atr", "relative_wick_pressure", "relative_close_location", "relative_vwap_atr",
            "relative_trend_15m", "relative_ema_slope_15m", "relative_vwap_slope_15m", "relative_body_dominance_5m", "relative_breakout_freshness"], source_names[5:14]):
        data[name] = sign * arrays[source]
    data["opening_ahead_clearance_atr"] = sign * np.where(side == 0, arrays["opening_high_atr"], arrays["opening_low_atr"])
    data["opening_range_location"] = sign * ratio(arrays["opening_high_atr"] + arrays["opening_low_atr"], arrays["opening_low_atr"] - arrays["opening_high_atr"])
    data["previous_day_ahead_clearance_atr"] = sign * np.where(side == 0, arrays["pdh_atr"], arrays["pdl_atr"])
    data["previous_day_behind_distance_atr"] = sign * np.where(side == 0, arrays["pdl_atr"], arrays["pdh_atr"])
    result = pd.DataFrame(data, index=frame.index)
    result.loc[~valid] = np.nan
    return result.replace([np.inf, -np.inf], np.nan)


def independent_raw_scores(models, frame):
    move = models.stage1.predict_proba(frame[models.move_features])[:, 1]
    if getattr(models, "direction_architecture", "direct") == "continuation":
        matrix = independent_setup_relative_features(frame)
        if list(matrix) != models.direction_features:
            raise AssertionError("Continuation feature order differs from the independent contract")
        np.testing.assert_allclose(frame[models.direction_features], matrix, rtol=1e-12, atol=1e-12)
        side = frame.price_action_side.to_numpy()
        if not np.isin(side, [0, 1, 2]).all():
            raise ValueError("Invalid causal setup side")
        q = models.stage2.predict_proba(matrix)[:, 1]
        call = np.where(side == 0, q, np.where(side == 1, 1 - q, .5))
    else:
        call = models.stage2.predict_proba(frame[models.direction_features])[:, 1]
    return move, call


def independent_scores(models, frame):
    """Read booster probabilities and replay the saved mapping without the scorer."""
    outputs = []
    for name, raw in zip(("stage1", "stage2"), independent_raw_scores(models, frame)):
        mapping = getattr(models, "calibration", {}).get(name, {})
        if mapping.get("method", "identity") == "identity":
            outputs.append(raw)
        elif mapping["method"] in {"sigmoid", "balanced_logit_offset"}:
            if not np.isfinite([mapping["slope"], mapping["intercept"]]).all() or mapping["slope"] <= 0:
                raise ValueError("Calibration must be monotone and finite")
            probabilities = np.clip(np.asarray(raw, dtype=np.float64), 1e-7, 1 - 1e-7)
            odds = np.log(probabilities / (1 - probabilities))
            linear = np.clip(mapping["intercept"] + mapping["slope"] * odds, -50, 50)
            outputs.append(1 / (1 + np.exp(-linear)))
        else:
            raise ValueError("Unknown calibration method")
    if getattr(models, "direction_architecture", "direct") == "continuation":
        outputs[1] = np.where(frame.price_action_side.to_numpy() == 2, .5, outputs[1])
    return tuple(outputs)


def verify_calibration(models, frame, sessions, positions, config):
    """Refit and audit only the reserved 2024 labels; never validation/test."""
    labels = independent_labels(frame, sessions, positions, config.labels)
    subset = frame.iloc[positions]
    metadata = getattr(models, "calibration", {})
    if set(metadata) != {"stage1", "stage2"}:
        return False
    for name, columns in [("stage1", models.move_features), ("stage2", models.direction_features)]:
        setups = independent_model_scope(models, subset)
        keep = setups & (labels != 2) if name == "stage2" else setups
        target = (labels[keep] == 0).astype(int) if name == "stage2" else (labels[keep] != 2).astype(int)
        data = subset.loc[keep]
        scores = independent_raw_scores(models, data)[0 if name == "stage1" else 1]
        times = pd.to_datetime(data.timestamp, utc=True)
        boundary = pd.Timestamp("2024-07-01T00:00:00+05:30")
        mapping_rows = (times + pd.Timedelta(minutes=config.labels.horizon) < boundary).to_numpy()
        audit_rows = (times >= boundary).to_numpy()
        expected = {"method": "identity", "rows": len(data), "mapping_fit_rows": int(mapping_rows.sum()),
                    "audit_rows": int(audit_rows.sum()), "audit_start": boundary.isoformat(),
                    "purge_minutes": config.labels.horizon,
                    "first_timestamp": str(data.timestamp.iloc[0]), "last_timestamp": str(data.timestamp.iloc[-1])}
        if (mapping_rows.sum() >= 100 and audit_rows.sum() >= 100
                and len(np.unique(target[mapping_rows])) == 2 and len(np.unique(target[audit_rows])) == 2):
            if name == "stage2":
                # Independent scalar optimizer: never call the trainer's fitter.
                def balanced(values, outcomes):
                    counts = np.bincount(outcomes, minlength=2)
                    weights = len(outcomes) / (2 * counts[outcomes])
                    p = np.clip(np.asarray(values, float), 1e-7, 1 - 1e-7)
                    odds = np.log(p) - np.log1p(-p)
                    lower, upper = -50., 50.
                    for _ in range(100):
                        offset = (lower + upper) / 2
                        probability = 1 / (1 + np.exp(-np.clip(odds + offset, -50, 50)))
                        if np.sum(weights * probability) / weights.sum() < .5:
                            lower = offset
                        else:
                            upper = offset
                    return (lower + upper) / 2, weights, odds
                mapping_offset, _, _ = balanced(scores[mapping_rows], target[mapping_rows])
                final_offset, weights, odds = balanced(scores, target)
                _, audit_weights, audit_odds = balanced(scores[audit_rows], target[audit_rows])
                held_out = 1 / (1 + np.exp(-np.clip(audit_odds + mapping_offset, -50, 50)))
                final = 1 / (1 + np.exp(-np.clip(odds + final_offset, -50, 50)))
                expected.update(method="balanced_logit_offset", slope=1., intercept=final_offset,
                    mapping_intercept=mapping_offset, audit_weighting="exact_class_balanced",
                    centering_target=.5, class_counts=np.bincount(target, minlength=2).tolist(),
                    raw_balanced_mean=float(np.average(scores, weights=weights)),
                    mapped_balanced_mean=float(np.average(final, weights=weights)),
                    raw_brier=float(brier_score_loss(target[audit_rows], scores[audit_rows], sample_weight=audit_weights)),
                    mapped_brier=float(brier_score_loss(target[audit_rows], held_out, sample_weight=audit_weights)),
                    raw_log_loss=float(log_loss(target[audit_rows], scores[audit_rows], sample_weight=audit_weights)),
                    mapped_log_loss=float(log_loss(target[audit_rows], held_out, sample_weight=audit_weights)))
                expected["audit_improved"] = (expected["mapped_brier"] < expected["raw_brier"]
                                              and expected["mapped_log_loss"] < expected["raw_log_loss"])
                assert_same(expected, metadata[name], "calibration." + name)
                continue
            probabilities = np.clip(scores.astype(float), 1e-7, 1 - 1e-7)
            logits = np.log(probabilities / (1 - probabilities))[:, None]
            mapping = LogisticRegression(C=1., solver="lbfgs").fit(logits[mapping_rows], target[mapping_rows])
            held_out = mapping.predict_proba(logits[audit_rows])[:, 1]
            expected.update(raw_brier=float(brier_score_loss(target[audit_rows], scores[audit_rows])),
                            mapped_brier=float(brier_score_loss(target[audit_rows], held_out)),
                            raw_log_loss=float(log_loss(target[audit_rows], scores[audit_rows])),
                            mapped_log_loss=float(log_loss(target[audit_rows], held_out)))
            for key, predictions in [("raw_balanced_accuracy", scores[audit_rows] >= .5),
                                      ("mapped_balanced_accuracy", held_out >= .5)]:
                truth = target[audit_rows]
                expected[key] = float(.5 * (
                    np.count_nonzero(predictions[truth == 1]) / np.count_nonzero(truth == 1)
                    + np.count_nonzero(~predictions[truth == 0]) / np.count_nonzero(truth == 0)))
            if (mapping.coef_[0, 0] > 0 and expected["mapped_brier"] < expected["raw_brier"]
                    and expected["mapped_log_loss"] < expected["raw_log_loss"]
                    and expected["mapped_balanced_accuracy"] >= expected["raw_balanced_accuracy"]
                    and expected["mapped_balanced_accuracy"] > .5):
                mapping.fit(logits, target)
                if mapping.coef_[0, 0] > 0:
                    expected.update(method="sigmoid", slope=float(mapping.coef_[0, 0]), intercept=float(mapping.intercept_[0]))
        assert_same(expected, metadata[name], "calibration." + name)
    return True


def independent_acceptance(metrics, stage1, profile="sniper"):
    resolved = metrics["resolved_directional_precision"]
    annual = metrics.get("annualized_signal_count")
    if profile in {"structural_sniper", "setup_sniper"}:
        return {
            "stage1_balanced_accuracy_above_chance": stage1["balanced_accuracy"] > .5,
            "strict_precision_at_least_55_percent": metrics["strict_directional_precision"] >= .55,
            "resolved_directional_precision_at_least_80_percent": resolved is not None and resolved >= .8,
            "at_least_30_resolved_signals": metrics["resolved_signal_count"] >= 30,
            "at_least_10_call_signals": metrics["signal_counts"]["CALL"] >= 10,
            "at_least_10_put_signals": metrics["signal_counts"]["PUT"] >= 10,
        }
    if profile == "precision_first":
        return {
            "stage1_balanced_accuracy_above_chance": stage1["balanced_accuracy"] > .5,
            "strict_precision_at_least_80_percent": metrics["strict_directional_precision"] >= .8,
            "resolved_directional_precision_at_least_80_percent": resolved is not None and resolved >= .8,
            "call_precision_at_least_80_percent": metrics["per_class"]["CALL"]["precision"] >= .8,
            "put_precision_at_least_80_percent": metrics["per_class"]["PUT"]["precision"] >= .8,
            "at_least_30_call_signals": metrics["signal_counts"]["CALL"] >= 30,
            "at_least_30_put_signals": metrics["signal_counts"]["PUT"] >= 30,
        }
    if profile == "active_moves":
        count = metrics["signal_count"]
        return {
            "stage1_balanced_accuracy_above_chance": stage1["balanced_accuracy"] > .5,
            "resolved_directional_precision_at_least_80_percent": resolved is not None and resolved >= .8,
            "strict_precision_at_least_55_percent": metrics["strict_directional_precision"] >= .55,
            "at_least_100_resolved_signals": metrics["resolved_signal_count"] >= 100,
            "average_2_to_3_signals_per_session": annual is not None and 504 <= annual <= 756,
            "both_directions_represented": count > 0 and all(n >= .15 * count for n in metrics["signal_counts"].values()),
        }
    return {
        "overall_accuracy_at_least_80_percent": metrics["accuracy"] >= .8,
        "stage1_balanced_accuracy_above_chance": stage1["balanced_accuracy"] > .5,
        "resolved_directional_precision_at_least_80_percent": resolved is not None and resolved >= .8,
        "at_least_10_resolved_signals": metrics["resolved_signal_count"] >= 10,
        "annualized_signal_count_between_50_and_100": annual is not None and 50 <= annual <= 100,
    }


def assert_same(a, b, name="root"):
    if isinstance(a, dict):
        if set(a) != set(b):
            raise AssertionError(f"{name}: keys differ")
        for k in a:
            assert_same(a[k], b[k], name + "." + k)
    elif isinstance(a, list):
        np.testing.assert_allclose(a, b, rtol=1e-10, atol=1e-10, err_msg=name)
    elif isinstance(a, (float, int)) and not isinstance(a, bool):
        if not np.isclose(a, b, rtol=1e-10, atol=1e-10):
            raise AssertionError(f"{name}: {a} != {b}")
    elif a != b:
        raise AssertionError(f"{name}: {a} != {b}")


def verify(run_dir, prepared=None):
    run_dir = Path(run_dir).resolve()
    protocol_path = run_dir / 'protocol.json'
    if protocol_path.exists() and json.loads(protocol_path.read_text(encoding='utf-8')).get('version') == 'raw_event_development_v3':
        from entry_ai.raw_events.workflow_verify import verify as verify_development
        from entry_ai.raw_events.replay import verify_evaluation
        receipt = verify_development(run_dir)
        if (run_dir / 'evaluation_2026' / 'results.json').exists():
            return verify_evaluation(run_dir)
        return receipt
    manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    frozen = json.loads((run_dir / "frozen_selection.json").read_text(encoding="utf-8"))
    checks = {}
    checks["feature_pipeline_version_matches"] = manifest.get("feature_pipeline_version") == FEATURE_PIPELINE_VERSION
    checks["source_hashes_match"] = all(digest(ROOT / path) == sha for path, sha in manifest["source_hashes"].items())
    checks["model_hashes_match"] = all(digest(run_dir / "model" / path) == sha for path, sha in manifest["model_hashes"].items())
    checks["frozen_selection_matches"] = (digest(run_dir / "frozen_selection.json") == manifest["selection_freeze_sha256"]
                                          and frozen["selected_candidate"]["policy"] == manifest["selected_policy"]
                                          and frozen["model_hashes"] == manifest["model_hashes"]
                                          and frozen["config"] == manifest["config"]
                                          and frozen["source_hashes"] == manifest["source_hashes"])
    checks["exactly_two_model_artifacts"] = sorted(p.name for p in (run_dir / "model").glob("*")) == [
        "metadata.json", "stage1_move.json", "stage2_direction.json"]
    models = EntryClassifiers.load(run_dir / "model")
    continuation = getattr(models, "direction_architecture", "direct") == "continuation"
    from entry_ai.features.setup_relative import SETUP_RELATIVE_FEATURES
    expected_features = SETUP_RELATIVE_FEATURES if continuation else DIRECTION_FEATURES
    checks["feature_schemas_match"] = models.move_features == MOVE_FEATURES and models.direction_features == expected_features
    forbidden = {"open", "high", "low", "close", "atr_14", "hour_of_day", "minute_of_hour", "time_sin", "time_cos",
                 "session_progress_percent", "atr_expansion", "realized_volatility_10", "rolling_volatility_20", "bollinger_width", "adx_14"}
    if continuation:
        checks["stage2_setup_relative_feature_contract"] = bool(
            models.direction_feature_version == "setup_relative_v1" and models.direction_features == SETUP_RELATIVE_FEATURES
            and not forbidden.intersection(models.direction_features))
    else:
        checks["stage2_signed_feature_contract"] = not bool(forbidden.intersection(models.direction_features))
    checks["both_models_binary_logistic"] = all(json.loads(getattr(models, name).get_booster().save_config())[
        "learner"]["objective"]["name"] == "binary:logistic" for name in ["stage1", "stage2"])
    if prepared is None:
        _, frame, sessions, _, fingerprint = prepare(manifest["symbol"])
    else:
        frame, sessions, fingerprint = prepared
    checks["data_and_feature_fingerprint_match"] = fingerprint == manifest["data_feature_fingerprint"]
    config_data = manifest["config"].copy()
    config_data["labels"] = BreakoutConfig(**config_data["labels"])
    config_data["model_candidates"] = tuple(map(tuple, config_data["model_candidates"]))
    config = TrainingConfig(**config_data)
    checks["direction_architecture_matches_configuration"] = bool(
        models.direction_architecture == config.direction_architecture
        == manifest.get("direction_architecture", "direct")
        == frozen["selected_candidate"].get("direction_architecture", "direct"))
    # Reconstruct partition membership directly, independently of partition_positions().
    timestamps = pd.to_datetime(frame.timestamp, utc=True)
    finite = np.isfinite(frame[models.model_input_features].to_numpy(float)).all(1)
    times = timestamps.dt.as_unit("ns").astype("int64").to_numpy()
    ids = sessions.to_numpy()
    eligible = np.zeros(len(frame), dtype=bool)
    h, lb = config.labels.horizon, config.labels.lookback - 1
    middle = np.arange(lb, len(frame) - h)
    eligible[middle] = (finite[middle] & (ids[middle - lb] == ids[middle + h])
                        & (times[middle] - times[middle - lb] == lb * 60_000_000_000)
                        & (times[middle + h] - times[middle] == h * 60_000_000_000))
    parts = {
        "train": np.flatnonzero(eligible & (timestamps >= pd.Timestamp(config.train_start)) & (timestamps <= pd.Timestamp(config.train_end))
                               & (timestamps + pd.Timedelta(minutes=h) < pd.Timestamp(config.validation_start))),
        "validation": np.flatnonzero(eligible & (timestamps >= pd.Timestamp(config.validation_start))
                                    & (timestamps <= pd.Timestamp(config.validation_end))
                                    & (timestamps + pd.Timedelta(minutes=h) < pd.Timestamp(config.test_start))),
        "test": np.flatnonzero(eligible & (timestamps >= pd.Timestamp(config.test_start))
            & (timestamps <= pd.Timestamp(config.test_end) if getattr(config, "test_end", None) else True)),
    }
    checks["purged_chronological_partitions"] = bool(
        timestamps.iloc[parts["train"][-1]] + pd.Timedelta(minutes=h) < timestamps.iloc[parts["validation"][0]]
        and timestamps.iloc[parts["validation"][-1]] + pd.Timedelta(minutes=h) < timestamps.iloc[parts["test"][0]])
    if config.policy_profile in {"structural_sniper", "setup_sniper"}:
        local = timestamps.dt.tz_convert("Asia/Kolkata")
        checks["requested_calendar_partitions"] = bool(
            local.iloc[parts["train"]].dt.year.between(2020, 2024).all()
            and local.iloc[parts["validation"]].dt.year.eq(2025).all()
            and local.iloc[parts["test"]].dt.year.eq(2026).all())
        checks["structural_and_session_veto_enabled"] = bool(
            manifest["selected_policy"].get("require_structural_alignment")
            and manifest["selected_policy"].get("block_chop_windows"))
        minute = local.dt.hour * 60 + local.dt.minute - (9 * 60 + 15)
        checks["session_clock_matches_ist_candles"] = bool(np.array_equal(frame.session_minute.to_numpy(), minute.to_numpy()))
    base_train = parts["train"]
    if getattr(config, "model_fit_end", None):
        base_train = base_train[(timestamps.iloc[base_train] <= pd.Timestamp(config.model_fit_end)).to_numpy()]
        base_train = base_train[(timestamps.iloc[base_train] + pd.Timedelta(minutes=h)
                                < pd.Timestamp(config.calibration_start)).to_numpy()]
    train_labels = independent_labels(frame, sessions, base_train, config.labels)
    setups = independent_model_scope(models, frame.iloc[base_train])
    targets = {"stage1": (train_labels[setups] != 2).astype(int),
               "stage2": (train_labels[setups & (train_labels != 2)] == 0).astype(int)}
    if continuation:
        direction_rows = setups & (train_labels != 2)
        sides = frame.iloc[base_train].price_action_side.to_numpy()[direction_rows]
        checks["continuation_training_has_directional_setups"] = bool(np.isin(sides, [0, 1]).all())
        targets["stage2"] = (train_labels[direction_rows] == sides).astype(int)
    checks["training_labels_valid"] = bool(np.all(train_labels >= 0))
    checks["training_rows_and_balanced_weights"] = all(
        models.training_rows[name] == len(target)
        and models.class_counts[name] == np.bincount(target, minlength=2).tolist()
        and np.allclose(models.class_weights[name], len(target) / (2 * np.bincount(target, minlength=2)), rtol=1e-12)
        for name, target in targets.items())
    if config.policy_profile == "setup_sniper":
        checks["models_trained_exclusively_on_structural_setups"] = bool(
            models.trigger_conditioned and getattr(models, "setup_rule", None) == {
                "minimum_strength": config.minimum_setup_strength,
                "max_extension_from_vwap_atr": config.max_extension_from_vwap_atr,
                "max_consecutive_bars": config.max_consecutive_bars}
            and 0 < setups.sum() < len(base_train))
        checks["setup_scope_matches_saved_metadata"] = manifest.get("setup_rule") == models.setup_rule
        selected_candidate = frozen["selected_candidate"]
        checks["selected_geometry_and_models_from_declared_validation_search"] = bool(
            selected_candidate in manifest["validation_candidates"]
            and selected_candidate["labels"] == manifest["config"]["labels"]
            and any(BreakoutConfig(**selected_candidate["labels"]) == BreakoutConfig(**declared)
                    for declared in manifest["config"]["label_candidates"])
            and [selected_candidate["max_depth"], selected_candidate["n_estimators"]] in manifest["config"]["model_candidates"]
            and all(candidate["search"]["selection_data"] == "validation_only"
                    for candidate in manifest["validation_candidates"]))
    if config.policy_profile in {"structural_sniper", "setup_sniper"}:
        calibration_positions = parts["train"][
            (timestamps.iloc[parts["train"]] >= pd.Timestamp(config.calibration_start)).to_numpy()]
        checks["calibration_excludes_booster_fit_validation_and_test"] = bool(
            timestamps.iloc[base_train[-1]] + pd.Timedelta(minutes=h) < timestamps.iloc[calibration_positions[0]]
            and timestamps.iloc[calibration_positions[-1]] + pd.Timedelta(minutes=h) < pd.Timestamp(config.validation_start)
            and not np.intersect1d(base_train, calibration_positions).size)
        checks["train_only_calibration_reproduced"] = verify_calibration(models, frame, sessions, calibration_positions, config)
    results = {}
    for name in tqdm(["validation", "test"], desc="Independent verification", unit="partition",
                     dynamic_ncols=True, disable=None):
        pos = parts[name]
        saved = pd.read_csv(run_dir / f"{name}_predictions.csv")
        np.testing.assert_array_equal(saved.position.to_numpy(), pos)
        labels = independent_labels(frame, sessions, pos, config.labels)
        np.testing.assert_array_equal(saved.label.to_numpy(), labels)
        # Reconstruct the observable policy timeline independently of the
        # trainer: unavailable future labels never suppress cooldown updates.
        timeline = np.flatnonzero(finite & (np.arange(len(frame)) >= pos[0])
                                  & (np.arange(len(frame)) <= pos[-1]))
        selected = np.searchsorted(timeline, pos)
        timeline_move, timeline_call = independent_scores(models, frame.iloc[timeline])
        timeline_decisions = independent_decisions(timeline_move, timeline_call, timeline,
            sessions.iloc[timeline].to_numpy(), manifest["selected_policy"], context=frame.iloc[timeline])
        move, call = timeline_move[selected], timeline_call[selected]
        np.testing.assert_allclose(saved.move_score, move, atol=1e-7, rtol=1e-7)
        np.testing.assert_allclose(saved.call_score, call, atol=1e-7, rtol=1e-7)
        decisions = timeline_decisions[selected]
        np.testing.assert_array_equal(saved.prediction.to_numpy(), decisions)
        metrics = independent_metrics(labels, decisions, trading_dates(frame.iloc[pos]))
        true_move = labels != 2
        setups = independent_model_scope(models, frame.iloc[pos])
        directional = true_move & setups
        stage1 = independent_binary(true_move[setups].astype(int), move[setups], ["NO_TRADE", "MOVE"])
        stage2 = independent_binary((labels[directional] == 0).astype(int), call[directional], ["PUT", "CALL"])
        assert_same(metrics, manifest["validation_metrics" if name == "validation" else "final_test_metrics"])
        assert_same(stage1, manifest["stage1_" + name])
        assert_same(stage2, manifest["stage2_" + name])
        accepted = independent_acceptance(metrics, stage1, config.policy_profile)
        assert_same(accepted, manifest[name + "_acceptance"])
        checks[name + "_predictions_hash_match"] = digest(run_dir / f"{name}_predictions.csv") == manifest["prediction_hashes"][name]
        checks[name + "_supervision_scores_policy_metrics_reproduced"] = True
        results[name] = {"metrics": metrics, "stage1": stage1, "stage2": stage2, "acceptance": accepted}
    grids = manifest["policy_search"]["threshold_grids"]
    checks["thresholds_from_validation_only"] = True
    validation_timeline = np.flatnonzero(finite & (timestamps >= pd.Timestamp(config.validation_start))
                                        & (timestamps <= pd.Timestamp(config.validation_end)))
    val_move, val_call = independent_scores(models, frame.iloc[validation_timeline])
    quantile_rows = np.ones(len(validation_timeline), dtype=bool)
    if config.policy_profile == "setup_sniper":
        expected_rule = {"minimum_strength": config.minimum_setup_strength,
                         "max_extension_from_vwap_atr": config.max_extension_from_vwap_atr,
                         "max_consecutive_bars": config.max_consecutive_bars}
        quantile_rows = independent_setup_mask(frame.iloc[validation_timeline], expected_rule)
        checks["threshold_population_is_causal_setups"] = bool(
            manifest["policy_search"].get("quantile_population") == "causal_setup_events_including_unknown_outcomes"
            and manifest["policy_search"].get("quantile_population_count") == int(quantile_rows.sum())
            and manifest["policy_search"].get("minimum_setup_strength") == config.minimum_setup_strength
            and manifest["policy_search"].get("quantile_setup_rule") == expected_rule)
        checks["setup_veto_enabled"] = bool(manifest["selected_policy"].get("require_setup_event"))
    call_rows, put_rows = quantile_rows.copy(), quantile_rows.copy()
    if config.policy_profile == "setup_sniper":
        side = frame.iloc[validation_timeline].price_action_side.to_numpy()
        call_rows &= side == 0
        put_rows &= side == 1
        checks["direction_specific_quantile_populations"] = manifest["policy_search"].get("quantile_population_counts") == {
            "move": int(quantile_rows.sum()), "call": int(call_rows.sum()), "put": int(put_rows.sum())}
    for key, scores in [("move", val_move[quantile_rows]), ("call", val_call[call_rows]),
                        ("put", 1 - val_call[put_rows])]:
        minimum = manifest["policy_search"]["threshold_floors"][key]
        calculated = np.unique(np.concatenate([
            np.maximum(minimum, np.quantile(scores, manifest["policy_search"]["quantiles"][key])),
            manifest["policy_search"]["fixed_thresholds"][key]]))
        checks["thresholds_from_validation_only"] &= bool(np.allclose(calculated, grids[key], rtol=1e-12, atol=1e-12)
            and manifest["selected_policy"][key + "_threshold"] in grids[key])
    checks["direction_margin_from_validation_grid"] = (
        manifest["selected_policy"]["minimum_direction_margin"] in manifest["policy_search"]["direction_margin_grid"])
    if config.policy_profile == "structural_sniper":
        checks["price_strength_from_validation_grid"] = manifest["selected_policy"]["minimum_price_strength"] in manifest[
            "policy_search"]["price_strength_grid"]
        strengths = frame.iloc[validation_timeline].price_action_strength.to_numpy(float)
        strengths = strengths[np.isfinite(strengths) & (strengths > 0)]
        expected_strength = np.unique(np.r_[[.75, 1.5, 2.5],
            np.quantile(strengths, manifest["policy_search"]["price_strength_quantiles"]) if len(strengths) else []])
        expected_margin = np.unique(np.r_[[.1, .25, .4], np.maximum(.1,
            np.quantile(np.abs(2 * val_call - 1), manifest["policy_search"]["direction_margin_quantiles"]))])
        checks["price_strength_and_margin_quantiles_validation_only"] = bool(
            np.allclose(expected_strength, manifest["policy_search"]["price_strength_grid"], rtol=1e-12, atol=1e-12)
            and np.allclose(expected_margin, manifest["policy_search"]["direction_margin_grid"], rtol=1e-12, atol=1e-12))
    if config.policy_profile == "setup_sniper":
        search, policy = manifest["policy_search"], manifest["selected_policy"]
        checks["setup_search_strength_confirmation_and_margin_grids"] = bool(
            search["direction_margin_grid"] == [.10, .25, .40]
            and search["price_strength_grid"] == [.75, 1.5]
            and search["maximum_price_strength_grid"] == [3., 5.]
            and search["confirmation_grid"] == [1, 2]
            and policy["minimum_price_strength"] in search["price_strength_grid"]
            and policy.get("maximum_price_strength") in search["maximum_price_strength_grid"]
            and policy["confirmation_bars"] in search["confirmation_grid"])
        declared_profiles = [[.75, 5., 6., 6, 1], [.75, 3., 3., 3, 1],
            [1.5, 3., 6., 6, 1], [1.5, 5., 3., 6, 1], [.75, 5., 6., 6, 2], [.75, 3., 3., 3, 2]]
        checks["anti_exhaustion_policy_from_declared_grid"] = bool(
            search.get("structural_profiles") == declared_profiles and
            [policy["minimum_price_strength"], policy["maximum_price_strength"],
             policy.get("max_extension_from_vwap_atr"), policy.get("max_consecutive_bars"),
             policy["confirmation_bars"]] in declared_profiles)
    expected_eligibility = all(all(results[name]["acceptance"].values()) for name in ["validation", "test"])
    checks["deployment_gate_matches_independent_metrics"] = manifest["deployment_eligible"] == expected_eligibility
    report = {
        "run_id": manifest["run_id"], "test_evaluated": True,
        "verification_passed": bool(all(checks.values())), "integrity_checks": checks,
        "confusion_matrix_order": ["CALL", "PUT", "NO_TRADE"], **results,
        "acceptance_independently_verified": {name: results[name]["acceptance"] for name in ["validation", "test"]},
        "scope": "Independent scalar supervision and policy replay, saved binary models, manual/sklearn metric reproduction; "
                 "passing integrity checks does not imply meeting performance targets.",
    }
    save_json(run_dir / "verification.json", report)
    if not report["verification_passed"]:
        raise AssertionError({key: value for key, value in checks.items() if not value})
    return report


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python -m entry_ai.verify_classification_run RUN_DIRECTORY")
    print("Verification started...", flush=True)
    result = verify(sys.argv[1])
    print(f"Verification complete. Passed: {result['verification_passed']}. "
          f"Report saved: {Path(sys.argv[1]) / 'verification.json'}", flush=True)
