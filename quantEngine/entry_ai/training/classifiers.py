import json
from pathlib import Path

import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.utils.class_weight import compute_sample_weight
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, log_loss

from entry_ai.artifacts import save_json
from entry_ai.features.classification import MOVE_FEATURES, DIRECTION_FEATURES, MODEL_INPUT_FEATURES
from entry_ai.trading_calendar import FEATURE_PIPELINE_VERSION


class EntryClassifiers:
    @staticmethod
    def feature_schema(direction_architecture="direct"):
        if direction_architecture == "direct":
            return list(DIRECTION_FEATURES), list(MODEL_INPUT_FEATURES), "signed_direction_v9"
        if direction_architecture == "continuation":
            from entry_ai.features.setup_relative import SETUP_RELATIVE_FEATURES, SETUP_RELATIVE_VERSION
            # Preserve the existing candle eligibility/warmup population. Only
            # the Stage 2 learner's columns change, not its observable timeline.
            return (list(SETUP_RELATIVE_FEATURES),
                    list(dict.fromkeys(MODEL_INPUT_FEATURES + SETUP_RELATIVE_FEATURES)),
                    SETUP_RELATIVE_VERSION)
        raise ValueError("Unknown direction architecture: " + str(direction_architecture))

    @staticmethod
    def setup_sides(X):
        if "price_action_side" not in X:
            raise ValueError("Continuation inference requires causal price_action_side")
        sides = X.price_action_side.to_numpy()
        if not np.isin(sides, [0, 1, 2]).all():
            raise ValueError("Expected causal setup sides CALL=0, PUT=1, NONE=2")
        return sides

    def fit(self, X, labels, max_depth=3, n_estimators=180, setup_rule=None,
            direction_architecture="direct"):
        self.direction_architecture = direction_architecture
        self.direction_features, self.model_input_features, self.direction_feature_version = self.feature_schema(direction_architecture)
        if direction_architecture == "continuation" and setup_rule is None:
            raise ValueError("Continuation training requires an explicit causal setup rule")
        y = np.asarray(labels)
        if y.ndim != 1 or len(X) != len(y) or not np.isin(y, [0, 1, 2]).all():
            raise ValueError("Expected aligned CALL=0, PUT=1, NO_TRADE=2 labels")
        if not np.isfinite(X[self.model_input_features].to_numpy(float)).all():
            raise ValueError("Model inputs must be finite stationary features")
        move = y != 2
        self.setup_rule = setup_rule
        self.trigger_conditioned = setup_rule is not None
        self.calibration = {}
        setups = self.setup_mask(X)
        direction_rows = setups & move
        targets = {"stage1": move[setups].astype(int), "stage2": (y[direction_rows] == 0).astype(int)}
        if direction_architecture == "continuation":
            sides = self.setup_sides(X)
            if not np.isin(sides[direction_rows], [0, 1]).all():
                raise ValueError("Continuation targets require directional setups")
            targets["stage2"] = (y[direction_rows] == sides[direction_rows]).astype(int)
        self.move_features = list(MOVE_FEATURES)
        self.class_weights, self.training_rows, self.class_counts = {}, {}, {}
        params = dict(objective="binary:logistic", tree_method="hist", n_jobs=1,
                      random_state=42, max_depth=max_depth, n_estimators=n_estimators,
                      min_child_weight=20 if setup_rule else 100, learning_rate=.04, subsample=.7,
                      colsample_bytree=.7, reg_lambda=20 if setup_rule else 50, reg_alpha=2 if setup_rule else 5)
        for name, mask, columns in [
            ("stage1", setups, self.move_features),
            ("stage2", direction_rows, self.direction_features),
        ]:
            target = targets[name]
            if len(np.unique(target)) != 2:
                raise ValueError(f"{name} requires both binary classes")
            weights = compute_sample_weight("balanced", target)
            stage_params = dict(params)
            if name == "stage2" and setup_rule is not None:
                # Setup conditioning yields far fewer observations than general
                # candle fitting. Limit split freedom on this smaller sample.
                stage_params.update(min_child_weight=100, reg_lambda=60,
                                    reg_alpha=5, subsample=.65, colsample_bytree=.5)
            model = xgb.XGBClassifier(**stage_params)
            model.fit(X.loc[mask, columns], target, sample_weight=weights)
            setattr(self, name, model)
            self.training_rows[name] = len(target)
            self.class_counts[name] = np.bincount(target, minlength=2).tolist()
            self.class_weights[name] = [float(weights[target == value][0]) for value in [0, 1]]
        return self

    def setup_mask(self, X):
        if getattr(self, "setup_rule", None) is not None:
            from entry_ai.decision.setup_events import setup_event_mask
            return setup_event_mask(X, **self.setup_rule)
        if self.trigger_conditioned:
            return X.price_action_side.to_numpy() != 2
        return np.ones(len(X), bool)

    @staticmethod
    def apply_calibration(scores, calibration):
        if calibration.get("method") not in {"sigmoid", "balanced_logit_offset"}:
            return scores
        clipped = np.clip(scores.astype(float), 1e-7, 1 - 1e-7)
        z = calibration["slope"] * np.log(clipped / (1 - clipped)) + calibration["intercept"]
        return 1 / (1 + np.exp(-np.clip(z, -50, 50)))

    @staticmethod
    def balanced_logit_intercept(scores, target):
        """Correct the binary prior without stretching scores or changing ranks.

        With exact class-balanced weights, the fixed-slope log-loss optimum has
        weighted mean probability 0.5. This is a balanced-prior ranking score,
        not an estimate of the natural market class probability.
        """
        scores, target = np.asarray(scores, float), np.asarray(target)
        if scores.shape != target.shape or scores.ndim != 1 or set(np.unique(target)) != {0, 1}:
            raise ValueError("Balanced centering requires aligned binary classes")
        if not np.isfinite(scores).all() or np.any((scores < 0) | (scores > 1)):
            raise ValueError("Balanced centering requires finite probabilities")
        weights = compute_sample_weight("balanced", target)
        clipped = np.clip(scores, 1e-7, 1 - 1e-7)
        logits = np.log(clipped / (1 - clipped))
        low, high = -50., 50.
        for _ in range(100):
            middle = (low + high) / 2
            mapped = 1 / (1 + np.exp(-np.clip(logits + middle, -50, 50)))
            if np.average(mapped, weights=weights) < .5:
                low = middle
            else:
                high = middle
        return float((low + high) / 2)

    def calibrate(self, X, labels, horizon=12):
        """2024 is held out from booster fitting; never use validation/test targets.

        Stage 1 retains an audited monotone sigmoid only if both losses improve.
        Stage 2 uses a fixed-slope balanced-prior correction, audited on the
        second half and refit on the reserve. It cannot improve rank ordering.
        """
        labels = np.asarray(labels)
        if labels.ndim != 1 or len(labels) != len(X) or not np.isin(labels, [0, 1, 2]).all():
            raise ValueError("Expected aligned CALL=0, PUT=1, NO_TRADE=2 calibration labels")
        reserve_times = pd.to_datetime(X["timestamp"], utc=True).dt.tz_convert("Asia/Kolkata")
        if reserve_times.isna().any() or not (reserve_times.dt.year == 2024).all():
            raise ValueError("Calibration must use only the held-out 2024 training reserve")
        self.calibration = {}
        raw = self.predict_raw_scores(X)
        setups = self.setup_mask(X)
        for name, scores, mask, target in [
            ("stage1", raw[0], setups, (labels != 2).astype(int)),
            ("stage2", raw[1], setups & (labels != 2), (labels == 0).astype(int)),
        ]:
            scores, target = scores[mask], target[mask]
            if len(scores) == 0:
                raise ValueError(f"No calibration setup rows for {name}")
            times = pd.to_datetime(X.loc[mask, "timestamp"], utc=True)
            audit_start = pd.Timestamp("2024-07-01T00:00:00+05:30")
            mapping = (times + pd.Timedelta(minutes=horizon) < audit_start).to_numpy()
            audit = (times >= audit_start).to_numpy()
            info = {"method": "identity", "rows": len(scores), "mapping_fit_rows": int(mapping.sum()),
                    "audit_rows": int(audit.sum()), "audit_start": audit_start.isoformat(), "purge_minutes": horizon,
                    "first_timestamp": str(X.loc[mask, "timestamp"].iloc[0]),
                    "last_timestamp": str(X.loc[mask, "timestamp"].iloc[-1])}
            if mapping.sum() >= 100 and audit.sum() >= 100 and len(np.unique(target[mapping])) == 2 and len(np.unique(target[audit])) == 2:
                if name == "stage2":
                    offset = self.balanced_logit_intercept(scores[mapping], target[mapping])
                    calibrated = self.apply_calibration(scores[audit], {
                        "method": "balanced_logit_offset", "slope": 1., "intercept": offset})
                    audit_weights = compute_sample_weight("balanced", target[audit])
                    final_offset = self.balanced_logit_intercept(scores, target)
                    final = self.apply_calibration(scores, {
                        "method": "balanced_logit_offset", "slope": 1., "intercept": final_offset})
                    weights = compute_sample_weight("balanced", target)
                    info.update(method="balanced_logit_offset", slope=1., intercept=final_offset,
                        mapping_intercept=offset, audit_weighting="exact_class_balanced",
                        centering_target=.5, class_counts=np.bincount(target, minlength=2).tolist(),
                        raw_balanced_mean=float(np.average(scores, weights=weights)),
                        mapped_balanced_mean=float(np.average(final, weights=weights)),
                        raw_brier=float(brier_score_loss(target[audit], scores[audit], sample_weight=audit_weights)),
                        mapped_brier=float(brier_score_loss(target[audit], calibrated, sample_weight=audit_weights)),
                        raw_log_loss=float(log_loss(target[audit], scores[audit], sample_weight=audit_weights)),
                        mapped_log_loss=float(log_loss(target[audit], calibrated, sample_weight=audit_weights)))
                    info["audit_improved"] = (info["mapped_brier"] < info["raw_brier"]
                                              and info["mapped_log_loss"] < info["raw_log_loss"])
                    self.calibration[name] = info
                    continue
                clipped = np.clip(scores.astype(float), 1e-7, 1 - 1e-7)
                logits = np.log(clipped / (1 - clipped)).reshape(-1, 1)
                fitted = LogisticRegression(C=1., solver="lbfgs").fit(logits[mapping], target[mapping])
                calibrated = fitted.predict_proba(logits[audit])[:, 1]
                info.update(raw_brier=float(brier_score_loss(target[audit], scores[audit])),
                    mapped_brier=float(brier_score_loss(target[audit], calibrated)),
                    raw_log_loss=float(log_loss(target[audit], scores[audit])),
                    mapped_log_loss=float(log_loss(target[audit], calibrated)))
                # A natural-prior mapping can minimize log loss by predicting
                # MOVE everywhere in a tight-barrier setup population. Retain
                # discrimination at the fixed .5 classification threshold too.
                def balanced_accuracy(probability):
                    prediction = probability >= .5
                    return float(np.mean([np.mean(prediction[target[audit] == side] == side)
                                          for side in (0, 1)]))
                info.update(raw_balanced_accuracy=balanced_accuracy(scores[audit]),
                            mapped_balanced_accuracy=balanced_accuracy(calibrated))
                if (fitted.coef_[0, 0] > 0 and info["mapped_brier"] < info["raw_brier"]
                        and info["mapped_log_loss"] < info["raw_log_loss"]
                        and info["mapped_balanced_accuracy"] >= info["raw_balanced_accuracy"]
                        and info["mapped_balanced_accuracy"] > .5):
                    fitted.fit(logits, target)
                    if fitted.coef_[0, 0] > 0:
                        info.update(method="sigmoid", slope=float(fitted.coef_[0, 0]), intercept=float(fitted.intercept_[0]))
            self.calibration[name] = info
        return self

    def predict_raw_scores(self, X):
        if not np.isfinite(X[self.model_input_features].to_numpy(float)).all():
            raise ValueError("Model inputs must be finite")
        move = self.stage1.predict_proba(X[self.move_features])[:, 1]
        direction = self.stage2.predict_proba(X[self.direction_features])[:, 1]
        if getattr(self, "direction_architecture", "direct") == "continuation":
            sides = self.setup_sides(X)
            direction = np.select([sides == 0, sides == 1], [direction, 1 - direction], default=.5)
        return move, direction

    def predict_scores(self, X):
        move, call = tuple(self.apply_calibration(scores, getattr(self, "calibration", {}).get(name, {}))
                          for name, scores in zip(["stage1", "stage2"], self.predict_raw_scores(X)))
        if getattr(self, "direction_architecture", "direct") == "continuation":
            call = np.where(self.setup_sides(X) == 2, .5, call)
        return move, call

    def save(self, directory):
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        for name, filename in [("stage1", "stage1_move.json"), ("stage2", "stage2_direction.json")]:
            getattr(self, name).save_model(directory / filename)
        save_json(directory / "metadata.json", {
            "artifact_schema_version": 2,
            "architecture": "two_binary_market_classifiers",
            "direction_architecture": getattr(self, "direction_architecture", "direct"),
            "direction_feature_version": getattr(self, "direction_feature_version", "signed_direction_v9"),
            "feature_pipeline_version": FEATURE_PIPELINE_VERSION,
            "trigger_conditioned": self.trigger_conditioned,
            "setup_rule": self.setup_rule,
            "calibration": self.calibration,
            "stage1_features": self.move_features, "stage2_features": self.direction_features,
            "model_input_features": self.model_input_features,
            "class_weights": self.class_weights, "training_rows": self.training_rows,
            "class_counts": self.class_counts,
            "classes": {"stage1": ["NO_TRADE", "MOVE"], "stage2":
                ["REVERSAL", "CONTINUATION"] if getattr(self, "direction_architecture", "direct") == "continuation" else ["PUT", "CALL"]},
            "prediction_classes": {"stage1": ["NO_TRADE", "MOVE"], "stage2": ["PUT", "CALL"]},
            "direction_mapping": ("CALL=q on bullish setup, CALL=1-q on bearish setup; calibrate CALL; NONE=.5"
                if getattr(self, "direction_architecture", "direct") == "continuation" else "CALL=stage2 probability"),
            "calibration_targets": {"stage1": "MOVE", "stage2": "CALL"},
            "score_semantics": "Stage1: balanced booster with training-reserve sigmoid only when its chronological audit improves Brier and log loss. Stage2: fixed-slope log-odds intercept correction to mean 0.5 under exact class-balanced reserve weights; preserves ranks and represents a balanced prior, not natural event probabilities. Audit losses are reported even when they do not improve. Identity stages remain uncalibrated.",
            "parameters": {name: getattr(self, name).get_params() for name in ["stage1", "stage2"]},
        })

    @classmethod
    def load(cls, directory):
        directory = Path(directory)
        metadata = json.loads((directory / "metadata.json").read_text(encoding="utf-8"))
        if metadata.get("feature_pipeline_version") != FEATURE_PIPELINE_VERSION:
            raise ValueError("Model feature pipeline is incompatible; retrain with " + FEATURE_PIPELINE_VERSION)
        obj = cls()
        schema = metadata.get("artifact_schema_version", 1)
        if schema not in (1, 2):
            raise ValueError("Unsupported model artifact schema")
        obj.direction_architecture = metadata.get("direction_architecture", "direct")
        expected_direction, expected_inputs, expected_version = cls.feature_schema(obj.direction_architecture)
        if schema == 1 and obj.direction_architecture != "direct":
            raise ValueError("Continuation artifacts require explicit schema version 2")
        obj.direction_feature_version = metadata.get("direction_feature_version", "signed_direction_v9")
        if obj.direction_feature_version != expected_version:
            raise ValueError("Incompatible direction representation version")
        obj.trigger_conditioned = metadata.get("trigger_conditioned", False)
        obj.setup_rule = metadata.get("setup_rule")
        obj.calibration = metadata.get("calibration", {})
        obj.move_features, obj.direction_features = metadata["stage1_features"], metadata["stage2_features"]
        obj.model_input_features = metadata["model_input_features"]
        obj.class_weights, obj.class_counts = metadata["class_weights"], metadata["class_counts"]
        obj.training_rows = metadata["training_rows"]
        if (obj.move_features != MOVE_FEATURES or obj.direction_features != expected_direction
                or obj.model_input_features != expected_inputs):
            raise ValueError("Invalid saved feature union or architecture schema")
        if schema == 2:
            expected_classes = ["REVERSAL", "CONTINUATION"] if obj.direction_architecture == "continuation" else ["PUT", "CALL"]
            if ("direction_architecture" not in metadata or "direction_feature_version" not in metadata
                    or metadata.get("classes") != {"stage1": ["NO_TRADE", "MOVE"], "stage2": expected_classes}
                    or metadata.get("prediction_classes") != {"stage1": ["NO_TRADE", "MOVE"], "stage2": ["PUT", "CALL"]}
                    or metadata.get("calibration_targets") != {"stage1": "MOVE", "stage2": "CALL"}):
                raise ValueError("Invalid model target/probability contract")
        if obj.direction_architecture == "continuation" and (obj.setup_rule is None or not obj.trigger_conditioned):
            raise ValueError("Continuation artifacts require setup conditioning")
        for name, filename, columns in [
            ("stage1", "stage1_move.json", obj.move_features),
            ("stage2", "stage2_direction.json", obj.direction_features),
        ]:
            model = xgb.XGBClassifier()
            model.load_model(directory / filename)
            if model.get_booster().feature_names != columns:
                raise ValueError("Saved feature order does not match the model")
            setattr(obj, name, model)
        return obj
