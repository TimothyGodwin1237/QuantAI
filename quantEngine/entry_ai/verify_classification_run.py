"""Rebuild supervision and decisions independently of the training evaluator."""
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path[0] = str(Path(__file__).resolve().parents[1])

import json

import numpy as np
import pandas as pd
from sklearn.metrics import classification_report, confusion_matrix, roc_auc_score, average_precision_score

from entry_ai.artifacts import ROOT, digest, save_json
from entry_ai.config.training_config import TrainingConfig
from entry_ai.data.historical import prepare
from entry_ai.features.classification import MOVE_FEATURES, DIRECTION_FEATURES
from entry_ai.labeling.breakout import BreakoutConfig
from entry_ai.training.classifiers import EntryClassifiers
from entry_ai.trading_calendar import FEATURE_PIPELINE_VERSION, trading_dates


def independent_labels(frame, sessions, positions, config):
    close, high, low, atr = (frame[name].to_numpy(float) for name in ["close", "high", "low", "atr_pct"])
    time = pd.to_datetime(frame.timestamp, utc=True).dt.as_unit("ns").astype("int64").to_numpy()
    groups = np.asarray(sessions)
    labels = np.full(len(positions), -1, dtype=int)
    for k, i in enumerate(positions):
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
    price_action = policy.get("direction_source") == "price_action"
    for i, (m, c, position, session) in enumerate(zip(move, call, positions, sessions)):
        if m < policy["move_threshold"]:
            continue
        if abs(c - (1 - c)) + 1e-12 < policy["minimum_direction_margin"]:
            continue
        if price_action:
            side = int(np.asarray(context["price_action_side"])[i])
            if side == 2 or np.asarray(context["price_action_strength"])[i] < policy["minimum_price_strength"]:
                continue
        else:
            side = 0 if c >= .5 else 1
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


def independent_acceptance(metrics, stage1, profile="sniper"):
    resolved = metrics["resolved_directional_precision"]
    annual = metrics.get("annualized_signal_count")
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
    manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    frozen = json.loads((run_dir / "frozen_selection.json").read_text(encoding="utf-8"))
    checks = {}
    checks["feature_pipeline_version_matches"] = manifest.get("feature_pipeline_version") == FEATURE_PIPELINE_VERSION
    checks["source_hashes_match"] = all(digest(ROOT / path) == sha for path, sha in manifest["source_hashes"].items())
    checks["model_hashes_match"] = all(digest(run_dir / "model" / path) == sha for path, sha in manifest["model_hashes"].items())
    checks["frozen_selection_matches"] = (digest(run_dir / "frozen_selection.json") == manifest["selection_freeze_sha256"]
                                          and frozen["selected_candidate"]["policy"] == manifest["selected_policy"]
                                          and frozen["model_hashes"] == manifest["model_hashes"])
    checks["exactly_two_model_artifacts"] = sorted(p.name for p in (run_dir / "model").glob("*")) == [
        "metadata.json", "stage1_move.json", "stage2_direction.json"]
    models = EntryClassifiers.load(run_dir / "model")
    checks["feature_schemas_match"] = models.move_features == MOVE_FEATURES and models.direction_features == DIRECTION_FEATURES
    forbidden = {"open", "high", "low", "close", "atr_14", "hour_of_day", "minute_of_hour", "time_sin", "time_cos",
                 "session_progress_percent", "atr_expansion", "realized_volatility_10", "rolling_volatility_20", "bollinger_width", "adx_14"}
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
        "test": np.flatnonzero(eligible & (timestamps >= pd.Timestamp(config.test_start))),
    }
    checks["purged_chronological_partitions"] = bool(
        timestamps.iloc[parts["train"][-1]] + pd.Timedelta(minutes=h) < timestamps.iloc[parts["validation"][0]]
        and timestamps.iloc[parts["validation"][-1]] + pd.Timedelta(minutes=h) < timestamps.iloc[parts["test"][0]])
    train_labels = independent_labels(frame, sessions, parts["train"], config.labels)
    setups = frame.iloc[parts["train"]].price_action_side.to_numpy() != 2 if models.trigger_conditioned else np.ones(len(train_labels), bool)
    targets = {"stage1": (train_labels[setups] != 2).astype(int),
               "stage2": (train_labels[setups & (train_labels != 2)] == 0).astype(int)}
    checks["training_labels_valid"] = bool(np.all(train_labels >= 0))
    checks["training_rows_and_balanced_weights"] = all(
        models.training_rows[name] == len(target)
        and models.class_counts[name] == np.bincount(target, minlength=2).tolist()
        and np.allclose(models.class_weights[name], len(target) / (2 * np.bincount(target, minlength=2)), rtol=1e-12)
        for name, target in targets.items())
    results = {}
    for name in ["validation", "test"]:
        print("Independently verifying", name, flush=True)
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
        timeline_move, timeline_call = models.predict_scores(frame.iloc[timeline])
        timeline_decisions = independent_decisions(timeline_move, timeline_call, timeline,
            sessions.iloc[timeline].to_numpy(), manifest["selected_policy"], context=frame.iloc[timeline])
        move, call = timeline_move[selected], timeline_call[selected]
        np.testing.assert_allclose(saved.move_score, move, atol=1e-7, rtol=1e-7)
        np.testing.assert_allclose(saved.call_score, call, atol=1e-7, rtol=1e-7)
        decisions = timeline_decisions[selected]
        np.testing.assert_array_equal(saved.prediction.to_numpy(), decisions)
        metrics = independent_metrics(labels, decisions, trading_dates(frame.iloc[pos]))
        true_move = labels != 2
        setups = frame.iloc[pos].price_action_side.to_numpy() != 2 if models.trigger_conditioned else np.ones(len(labels), bool)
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
    val_move, val_call = models.predict_scores(frame.iloc[validation_timeline])
    for key, scores in [("move", val_move), ("call", val_call), ("put", 1 - val_call)]:
        minimum = manifest["policy_search"]["threshold_floors"][key]
        calculated = np.unique(np.concatenate([
            np.maximum(minimum, np.quantile(scores, manifest["policy_search"]["quantiles"][key])),
            manifest["policy_search"]["fixed_thresholds"][key]]))
        checks["thresholds_from_validation_only"] &= bool(np.array_equal(calculated, grids[key])
            and manifest["selected_policy"][key + "_threshold"] in grids[key])
    checks["direction_margin_from_validation_grid"] = (
        manifest["selected_policy"]["minimum_direction_margin"] in manifest["policy_search"]["direction_margin_grid"])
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
    verify(sys.argv[1])
