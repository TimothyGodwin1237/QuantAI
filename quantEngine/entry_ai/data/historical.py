import hashlib

import pandas as pd

from db.connection import get_engine, health_check
from entry_ai.artifacts import ROOT
from entry_ai.data.training_data_filter import filter_training_data
from entry_ai.features.classification import add_classification_features
from entry_ai.features.feature_generator import generate_features
from entry_ai.features.regime import add_regime_features
from entry_ai.features.specialist import add_specialist_features
from entry_ai.session_utils import assign_session_id


def load_historical_data(symbol="NIFTY"):
    if not health_check():
        raise RuntimeError("Database unavailable; start the PostgreSQL service from docker-compose.yml")
    query = """SELECT * FROM raw_underlying_candles
               WHERE symbol = %(symbol)s ORDER BY timestamp ASC, id ASC"""
    raw = pd.read_sql(query, get_engine(), params={"symbol": symbol})
    if raw.empty:
        raise ValueError(f"No historical candles for {symbol}; collect data before training")
    return raw


def prepare(symbol="NIFTY"):
    raw = load_historical_data(symbol)
    data, quality = filter_training_data(raw)
    data = data.reset_index(drop=True)
    if "interval" in data and data["interval"].nunique() != 1:
        raise ValueError("The breakout classifier requires one candle interval")
    sessions = assign_session_id(data)
    fingerprint = hashlib.sha256(pd.util.hash_pandas_object(data, index=True).values.tobytes())
    files = list((ROOT / "entry_ai/features").glob("*.py")) + [
        ROOT / "entry_ai/session_utils.py", ROOT / "entry_ai/data/training_data_filter.py"]
    for source in sorted(files):
        fingerprint.update(source.read_bytes())
    key = fingerprint.hexdigest()
    print("Generating causal stationary features from scratch (no disk cache)...", flush=True)
    features = add_classification_features(add_specialist_features(
        add_regime_features(generate_features(data, sessions), sessions), sessions), sessions)
    if not features.index.equals(data.index):
        raise ValueError("Feature generation changed row alignment")
    return raw, features, sessions, quality, key
