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
    columns = EntryClassifiers.feature_schema(getattr(config, "direction_architecture", "direct"))[1]
    finite = np.isfinite(frame[columns].to_numpy(float)).all(axis=1)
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
    columns = EntryClassifiers.feature_schema(getattr(config, "direction_architecture", "direct"))[1]
    finite = np.isfinite(frame[columns].to_numpy(float)).all(axis=1)
    timeline = np.flatnonzero(finite & (timestamps >= pd.Timestamp(config.validation_start))
                             & (timestamps <= pd.Timestamp(config.validation_end)))
    selected = np.searchsorted(timeline, positions)
    if np.any(selected >= len(timeline)) or not np.array_equal(timeline[selected], positions):
        raise ValueError("Validation positions must be inside the finite validation timeline")
    known_labels = np.full(len(timeline), -1, dtype=int)
    known_labels[selected] = labels
    return timeline, known_labels
