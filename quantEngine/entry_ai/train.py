import sys
from pathlib import Path
from zoneinfo import ZoneInfo

if __package__ in (None, ""):
    sys.path[0] = str(Path(__file__).resolve().parents[1])

from dataclasses import asdict, replace
from datetime import datetime, timezone
from uuid import uuid4

import numpy as np
import pandas as pd
from tqdm.auto import tqdm

from entry_ai.artifacts import ROOT, digest, save_json
from entry_ai.config.training_config import TrainingConfig
from entry_ai.data.historical import prepare
from entry_ai.decision.classification_policy import ConfidencePolicy, confidence_decisions, select_confidence_policy
from entry_ai.evaluation.classification import acceptance, binary_metrics, classification_metrics
from entry_ai.features.classification import MODEL_INPUT_FEATURES
from entry_ai.labeling.breakout import label_breakouts, BreakoutConfig
from entry_ai.training.classifiers import EntryClassifiers
from entry_ai.trading_calendar import FEATURE_PIPELINE_VERSION, trading_dates


def evaluate(models, frame, labels, positions, sessions, policy):
    # Missing future supervision must not remove observable candles from policy
    # state. Replay first, then select the rows whose outcomes can be scored.
    timeline = np.arange(positions[0], positions[-1] + 1)
    columns = getattr(models, "model_input_features", MODEL_INPUT_FEATURES)
    timeline = timeline[np.isfinite(frame.iloc[timeline][columns].to_numpy(float)).all(axis=1)]
    selected = np.searchsorted(timeline, positions)
    if np.any(selected >= len(timeline)) or not np.array_equal(timeline[selected], positions):
        raise ValueError("Evaluation positions must have finite model inputs")
    move, call = models.predict_scores(frame.iloc[timeline])
    decisions = confidence_decisions(move, call, timeline, sessions.iloc[timeline], policy, context=frame.iloc[timeline])
    move, call, decisions = move[selected], call[selected], decisions[selected]
    true_move = labels != 2
    setups = models.setup_mask(frame.iloc[positions]) if hasattr(models, "setup_mask") else (frame.iloc[positions].price_action_side.to_numpy() != 2 if models.trigger_conditioned else np.ones(len(labels), bool))
    directional = true_move & setups
    return {
        "policy": classification_metrics(labels, decisions, trading_dates(frame.iloc[positions])),
        "stage1": binary_metrics(true_move[setups].astype(int), move[setups], ["NO_TRADE", "MOVE"]),
        "stage2": binary_metrics((labels[directional] == 0).astype(int), call[directional], ["PUT", "CALL"]),
    }, pd.DataFrame({
        "position": positions, "timestamp": frame.iloc[positions]["timestamp"].to_numpy(),
        "session": sessions.iloc[positions].to_numpy(), "label": labels,
        "move_score": move, "call_score": call, "prediction": decisions,
    })


def partition_positions(frame, sessions, config):
    timestamp = pd.to_datetime(frame["timestamp"], utc=True)
    finite = np.isfinite(frame[MODEL_INPUT_FEATURES].to_numpy(float)).all(axis=1)
    # Future availability is eligibility only, never a model input.
    groups = pd.Series(np.asarray(sessions), index=frame.index)
    label_end = timestamp.groupby(groups).shift(-config.labels.horizon)
    complete = (label_end - timestamp == pd.Timedelta(minutes=config.labels.horizon)).to_numpy()
    past = timestamp.groupby(groups).shift(config.labels.lookback - 1)
    complete = complete & (timestamp - past == pd.Timedelta(minutes=config.labels.lookback - 1)).to_numpy()
    eligible = finite & complete
    boundaries = {key: pd.Timestamp(getattr(config, key)) for key in
                  ["train_end", "validation_start", "validation_end", "test_start"]}
    if not (boundaries["train_end"] < boundaries["validation_start"] < boundaries["validation_end"] < boundaries["test_start"]):
        raise ValueError("Chronological boundaries must strictly increase")
    partitions = {
        "train": np.flatnonzero(eligible & (timestamp >= pd.Timestamp(config.train_start))
            & (timestamp <= boundaries["train_end"]) & (label_end < boundaries["validation_start"])),
        "validation": np.flatnonzero(eligible & (timestamp >= boundaries["validation_start"])
                                    & (timestamp <= boundaries["validation_end"]) & (label_end < boundaries["test_start"])),
        "test": np.flatnonzero(eligible & (timestamp >= boundaries["test_start"])
                               & (timestamp <= pd.Timestamp(config.test_end))),
    }
    if any(len(pos) == 0 for pos in partitions.values()):
        raise ValueError("Every chronological partition must contain eligible rows")
    return partitions


def validation_timeline(frame, positions, labels, config):
    """Include observable unlabeled rows without using their future outcomes."""
    timestamps = pd.to_datetime(frame.timestamp, utc=True)
    finite = np.isfinite(frame[MODEL_INPUT_FEATURES].to_numpy(float)).all(axis=1)
    timeline = np.flatnonzero(finite & (timestamps >= pd.Timestamp(config.validation_start))
                             & (timestamps <= pd.Timestamp(config.validation_end)))
    selected = np.searchsorted(timeline, positions)
    if np.any(selected >= len(timeline)) or not np.array_equal(timeline[selected], positions):
        raise ValueError("Validation positions must be inside the finite validation timeline")
    known_labels = np.full(len(timeline), -1, dtype=int)
    known_labels[selected] = labels
    return timeline, known_labels


def generate_run_id(prefix="model"):
    now = datetime.now(ZoneInfo("Asia/Kolkata"))
    
    date_str = now.strftime("%Y-%m-%d")
    time_str = now.strftime("%H.%M.%S")
    
    run_id = f"{prefix}_{date_str}_({time_str})"
    return run_id

def run_pipeline(config=None, cleanup_inventory=None):
    config = config or TrainingConfig()
    run_id = generate_run_id()
    run_dir = ROOT / config.output_dir / run_id
    run_dir.mkdir(parents=True, exist_ok=False)
    print("Training started:", run_id, flush=True)
    raw, frame, sessions, quality, fingerprint = prepare(config.symbol)
    # Search all predeclared label/model variants using training and validation only.
    # The test labels are not constructed until the winning variant is frozen.
    prefix_end = int(np.searchsorted(pd.to_datetime(frame.timestamp, utc=True).dt.as_unit("ns").astype("int64"),
                                    pd.Timestamp(config.test_start).value))
    timestamps = pd.to_datetime(frame.timestamp, utc=True)
    best, candidates = None, []
    geometry_grid = config.label_candidates or (asdict(config.labels),)
    for geometry in tqdm(geometry_grid, desc="Label geometries", unit="geometry", dynamic_ncols=True, disable=None):
        candidate_config = replace(config, labels=BreakoutConfig(**geometry))
        positions = partition_positions(frame, sessions, candidate_config)
        train_pos, val_pos = positions["train"], positions["validation"]
        prefix_labels = label_breakouts(frame.iloc[:prefix_end], sessions.iloc[:prefix_end], candidate_config.labels)["label"]
        y_train, y_val = prefix_labels[train_pos], prefix_labels[val_pos]
        fit_mask = ((timestamps.iloc[train_pos] <= pd.Timestamp(config.model_fit_end))
            & (timestamps.iloc[train_pos] + pd.Timedelta(minutes=candidate_config.labels.horizon) < pd.Timestamp(config.calibration_start))).to_numpy()
        calibration_mask = (timestamps.iloc[train_pos] >= pd.Timestamp(config.calibration_start)).to_numpy()
        if not fit_mask.any() or not calibration_mask.any() or np.any(y_train < 0) or np.any(y_val < 0):
            raise ValueError("Invalid fitting/calibration/validation partitions")
        val_timeline, timeline_labels = validation_timeline(frame, val_pos, y_val, candidate_config)
        for depth, trees in tqdm(config.model_candidates, desc="Training candidates", unit="model",
                                 leave=False, dynamic_ncols=True, disable=None):
            models = EntryClassifiers().fit(frame.iloc[train_pos[fit_mask]], y_train[fit_mask],
                max_depth=depth, n_estimators=trees, setup_rule={
                    "minimum_strength": config.minimum_setup_strength,
                    "max_extension_from_vwap_atr": config.max_extension_from_vwap_atr,
                    "max_consecutive_bars": config.max_consecutive_bars})
            models.calibrate(frame.iloc[train_pos[calibration_mask]], y_train[calibration_mask], candidate_config.labels.horizon)
            move, call = models.predict_scores(frame.iloc[val_timeline])
            selected = select_confidence_policy(timeline_labels, move, call, val_timeline, sessions.iloc[val_timeline],
                candidate_config.labels.horizon, exposure_sessions=trading_dates(frame.iloc[val_timeline]),
                profile=config.policy_profile, context=frame.iloc[val_timeline])
            # Stage1 chance gate is part of model selection, not only the final report.
            scored = timeline_labels >= 0
            setup_rows = models.setup_mask(frame.iloc[val_timeline]) & scored
            stage1_validation = binary_metrics((timeline_labels[setup_rows] != 2).astype(int),
                                               move[setup_rows], ["NO_TRADE", "MOVE"])
            gates = acceptance(selected["metrics"], stage1_validation, config.policy_profile)
            selected["accepted"] = all(gates.values())
            selected["selection_key"] = [int(selected["accepted"]), *selected["selection_key"]]
            candidate = {"max_depth": depth, "n_estimators": trees, "labels": asdict(candidate_config.labels),
                         "validation_acceptance": gates, "stage1_validation": stage1_validation, **selected}
            candidates.append(candidate)
            if best is None or selected["selection_key"] > best["selection_key"]:
                best = {**candidate, "models": models, "config_object": candidate_config}
            save_json(run_dir / "validation_search.json", {"selection_data": "2025 validation only",
                "test_evaluated": False, "candidates": candidates})
    config = best.pop("config_object")
    models = best.pop("models")
    positions = partition_positions(frame, sessions, config)
    train_pos, val_pos = positions["train"], positions["validation"]
    prefix_labels = label_breakouts(frame.iloc[:prefix_end], sessions.iloc[:prefix_end], config.labels)["label"]
    y_train, y_val = prefix_labels[train_pos], prefix_labels[val_pos]
    fit_mask = ((timestamps.iloc[train_pos] <= pd.Timestamp(config.model_fit_end))
        & (timestamps.iloc[train_pos] + pd.Timedelta(minutes=config.labels.horizon) < pd.Timestamp(config.calibration_start))).to_numpy()
    calibration_mask = (timestamps.iloc[train_pos] >= pd.Timestamp(config.calibration_start)).to_numpy()
    policy = ConfidencePolicy(**best["policy"])
    models.save(run_dir / "model")
    validation, val_predictions = evaluate(models, frame, y_val, val_pos, sessions, policy)
    val_predictions.to_csv(run_dir / "validation_predictions.csv", index=False)
    model_files = [run_dir / "model" / filename for filename in
                   ["stage1_move.json", "stage2_direction.json", "metadata.json"]]
    source_hashes = {str(p.relative_to(ROOT)): digest(p) for p in sorted((ROOT / "entry_ai").rglob("*.py"))}
    frozen = {
        "feature_pipeline_version": FEATURE_PIPELINE_VERSION,
        "frozen_at_utc": datetime.now(timezone.utc).isoformat(),
        "config": asdict(config), "selected_candidate": best,
        "model_hashes": {p.name: digest(p) for p in model_files},
        "source_hashes": source_hashes, "selection_data": "train and validation only",
    }
    save_json(run_dir / "frozen_selection.json", frozen)
    # Frozen policy is always evaluated. No test-dependent retry or threshold adjustment.
    with tqdm(total=3, desc="Test evaluation and replay", unit="stage", dynamic_ncols=True,
              disable=None) as progress:
        all_labels = label_breakouts(frame, sessions, config.labels)["label"]
        progress.update()
        test_pos = positions["test"]
        test, test_predictions = evaluate(models, frame, all_labels[test_pos], test_pos, sessions, policy)
        test_predictions.to_csv(run_dir / "test_predictions.csv", index=False)
        progress.update()
        from entry_ai.evaluation.replay_audit import replay_audit
        replay_predictions, replay_report = replay_audit(models, frame, sessions, all_labels, policy, config.test_start, config.test_end)
        replay_predictions.to_csv(run_dir / "test_replay_predictions.csv", index=False)
        save_json(run_dir / "replay_metrics.json", replay_report)
        progress.update()
    reloaded = EntryClassifiers.load(run_dir / "model")
    score_roundtrip = all(np.array_equal(a, b) for a, b in zip(
        models.predict_scores(frame.iloc[test_pos]), reloaded.predict_scores(frame.iloc[test_pos])))
    if not score_roundtrip:
        raise RuntimeError("Saved models do not reproduce prediction scores")
    split_details = {}
    for name, pos in positions.items():
        split_details[name] = {
            "rows": len(pos), "first_timestamp": frame.iloc[pos[0]].timestamp,
            "last_timestamp": frame.iloc[pos[-1]].timestamp,
            "label_counts": np.bincount(all_labels[pos], minlength=3).tolist(),
        }
    validation_acceptance = acceptance(validation["policy"], validation["stage1"], config.policy_profile)
    test_acceptance = acceptance(test["policy"], test["stage1"], config.policy_profile)
    validation_eligible = best["accepted"] and all(validation_acceptance.values())
    deployment_eligible = validation_eligible and all(test_acceptance.values())
    manifest = {
        "run_id": run_id, "status": ("accepted" if deployment_eligible else
            "rejected_validation" if not validation_eligible else "rejected_test"), "test_evaluated": True,
        "feature_pipeline_version": FEATURE_PIPELINE_VERSION, "deployment_eligible": deployment_eligible,
        "policy_profile": config.policy_profile,
        "diagnostic_only": not deployment_eligible,
        "architecture": "two_binary_market_classifiers", "symbol": config.symbol,
        "data_source": "raw_underlying_candles", "raw_rows": len(raw), "cleaned_rows": len(frame),
        "data_quality": quality, "data_feature_fingerprint": fingerprint,
        "feature_storage": "in_memory_only; standalone verification rebuilds from database",
        "cleanup": cleanup_inventory or {},
        "config": asdict(config), "split": split_details, "label_order": ["CALL", "PUT", "NO_TRADE"],
        "label_definition": ("First future CLOSE within the configured horizon to reach either symmetric barrier "
            "+/- max(minimum_move, atr_multiple * ATR/close), measured from current candle close. "
            "CALL=up first, PUT=down first, NO_TRADE=neither. Reversals before horizon end do not erase an earlier move. "
            "Close-based market classification only; no intrabar fills, transaction costs or option P&L."
            if config.labels.outcome == "first_passage" else "Terminal close breakout with path efficiency."),
        "stage1_features": models.move_features, "stage2_features": models.direction_features,
        "class_weights": models.class_weights, "training_rows": models.training_rows,
        "calibration": models.calibration,
        "training_subsets": {"booster_fit_rows": int(fit_mask.sum()), "calibration_rows": int(calibration_mask.sum()),
                             "calibration_data": "2024 training reserve only; no 2025/2026 labels"},
        "classifier_evaluation_scope": "Stage1: causal structural setup rows; Stage2: move outcomes within those same setups. Policy metrics cover all eligible candles.",
        "setup_rule": models.setup_rule,
        "class_counts": models.class_counts,
        "selected_model": {"max_depth": best["max_depth"], "n_estimators": best["n_estimators"]},
        "selected_policy": best["policy"], "policy_search": best["search"],
        "validation_candidates": candidates,
        "validation_metrics": validation["policy"], "final_test_metrics": test["policy"],
        "stage1_validation": validation["stage1"], "stage1_test": test["stage1"],
        "stage2_validation": validation["stage2"], "stage2_test": test["stage2"],
        "validation_acceptance": validation_acceptance,
        "test_acceptance": test_acceptance,
        "feature_importance": {name: dict(zip(columns, model.feature_importances_.tolist())) for name, columns, model in
                               [("stage1", models.move_features, models.stage1), ("stage2", models.direction_features, models.stage2)]},
        "saved_model_score_roundtrip_exact": score_roundtrip,
        "source_hashes": source_hashes, "model_hashes": frozen["model_hashes"],
        "selection_freeze_sha256": digest(run_dir / "frozen_selection.json"),
        "prediction_hashes": {name: digest(run_dir / f"{name}_predictions.csv") for name in ["validation", "test"]},
        "limitations": [
            "Calibration is audited on a training-only reserve; identity stages retain uncalibrated balanced scores. Calibration cannot create directional information.",
            "Signal cooldown de-clusters alerts; it does not represent order execution.",
            "Overall accuracy must be compared with the NO_TRADE baseline; strict precision includes NO_TRADE false positives.",
            "Resolved precision excludes NO_TRADE labels and must not be presented as precision of all signals.",
            "This historical test period was inspected in earlier experiments; a fresh prospective period is needed for unbiased performance confirmation.",
            "Eligible evaluation rows require complete future supervision windows; live rows with missing future data cannot be evaluated retrospectively.",
        ],
    }
    save_json(run_dir / "manifest.json", manifest)
    from entry_ai.verify_classification_run import verify
    verification = verify(run_dir, prepared=(frame, sessions, fingerprint))
    manifest["acceptance_independently_verified"] = verification["acceptance_independently_verified"]
    manifest["verification_passed"] = verification["verification_passed"]
    manifest["verification_checks"] = verification["integrity_checks"]
    save_json(run_dir / "manifest.json", manifest)
    print(f"Training complete. Model saved: {run_dir}. "
          f"Status: {manifest['status']}; deployment eligible: {deployment_eligible}.", flush=True)
    return run_dir


if __name__ == "__main__":
    run_pipeline()
