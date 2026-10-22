import json
from pathlib import Path

import numpy as np
import xgboost as xgb
from sklearn.utils.class_weight import compute_sample_weight

from entry_ai.artifacts import save_json
from entry_ai.features.classification import MOVE_FEATURES, DIRECTION_FEATURES, MODEL_INPUT_FEATURES
from entry_ai.trading_calendar import FEATURE_PIPELINE_VERSION


class EntryClassifiers:
    def fit(self, X, labels, max_depth=3, n_estimators=180):
        y = np.asarray(labels)
        if y.ndim != 1 or len(X) != len(y) or not np.isin(y, [0, 1, 2]).all():
            raise ValueError("Expected aligned CALL=0, PUT=1, NO_TRADE=2 labels")
        if not np.isfinite(X[MODEL_INPUT_FEATURES].to_numpy(float)).all():
            raise ValueError("Model inputs must be finite stationary features")
        move = y != 2
        self.trigger_conditioned = "price_action_side" in X
        setups = X["price_action_side"].to_numpy() != 2 if self.trigger_conditioned else np.ones(len(y), bool)
        direction_rows = setups & move
        targets = {"stage1": move[setups].astype(int), "stage2": (y[direction_rows] == 0).astype(int)}
        self.move_features, self.direction_features = list(MOVE_FEATURES), list(DIRECTION_FEATURES)
        self.model_input_features = list(MODEL_INPUT_FEATURES)
        self.class_weights, self.training_rows, self.class_counts = {}, {}, {}
        params = dict(objective="binary:logistic", tree_method="hist", n_jobs=1,
                      random_state=42, max_depth=max_depth, n_estimators=n_estimators,
                      min_child_weight=100, learning_rate=.04, subsample=.7,
                      colsample_bytree=.7, reg_lambda=50, reg_alpha=5)
        for name, mask, columns in [
            ("stage1", setups, self.move_features),
            ("stage2", direction_rows, self.direction_features),
        ]:
            target = targets[name]
            if len(np.unique(target)) != 2:
                raise ValueError(f"{name} requires both binary classes")
            weights = compute_sample_weight("balanced", target)
            model = xgb.XGBClassifier(**params)
            model.fit(X.loc[mask, columns], target, sample_weight=weights)
            setattr(self, name, model)
            self.training_rows[name] = len(target)
            self.class_counts[name] = np.bincount(target, minlength=2).tolist()
            self.class_weights[name] = [float(weights[target == value][0]) for value in [0, 1]]
        return self

    def predict_scores(self, X):
        if not np.isfinite(X[self.model_input_features].to_numpy(float)).all():
            raise ValueError("Model inputs must be finite")
        return (self.stage1.predict_proba(X[self.move_features])[:, 1],
                self.stage2.predict_proba(X[self.direction_features])[:, 1])

    def save(self, directory):
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        for name, filename in [("stage1", "stage1_move.json"), ("stage2", "stage2_direction.json")]:
            getattr(self, name).save_model(directory / filename)
        save_json(directory / "metadata.json", {
            "architecture": "two_binary_market_classifiers",
            "feature_pipeline_version": FEATURE_PIPELINE_VERSION,
            "trigger_conditioned": self.trigger_conditioned,
            "stage1_features": self.move_features, "stage2_features": self.direction_features,
            "model_input_features": self.model_input_features,
            "class_weights": self.class_weights, "training_rows": self.training_rows,
            "class_counts": self.class_counts,
            "classes": {"stage1": ["NO_TRADE", "MOVE"], "stage2": ["PUT", "CALL"]},
            "score_semantics": "class-balanced binary logistic scores; natural-frequency probabilities are not calibrated",
            "parameters": {name: getattr(self, name).get_params() for name in ["stage1", "stage2"]},
        })

    @classmethod
    def load(cls, directory):
        directory = Path(directory)
        metadata = json.loads((directory / "metadata.json").read_text(encoding="utf-8"))
        if metadata.get("feature_pipeline_version") != FEATURE_PIPELINE_VERSION:
            raise ValueError("Model feature pipeline is incompatible; retrain with " + FEATURE_PIPELINE_VERSION)
        obj = cls()
        obj.trigger_conditioned = metadata.get("trigger_conditioned", False)
        obj.move_features, obj.direction_features = metadata["stage1_features"], metadata["stage2_features"]
        obj.model_input_features = metadata["model_input_features"]
        obj.class_weights, obj.class_counts = metadata["class_weights"], metadata["class_counts"]
        obj.training_rows = metadata["training_rows"]
        if obj.model_input_features != list(dict.fromkeys(obj.move_features + obj.direction_features)):
            raise ValueError("Invalid saved feature union")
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
