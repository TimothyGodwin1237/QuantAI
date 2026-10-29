import hashlib

import pandas as pd
from tqdm.auto import tqdm

from entry_ai.data.database import get_engine, health_check
from entry_ai.artifacts import ROOT
from entry_ai.data.training_data_filter import filter_training_data
from entry_ai.features.feature_generator import build_causal_features
from entry_ai.session_utils import assign_session_id


def load_historical_data(symbol="NIFTY"):
    if not health_check():
        raise RuntimeError("Database unavailable; start the PostgreSQL service from docker-compose.yml")
    query = """SELECT * FROM raw_underlying_candles
               WHERE symbol = %(symbol)s AND interval = 'ONE_MINUTE' ORDER BY timestamp ASC, id ASC"""
    with tqdm(total=1, desc="Loading historical candles", unit="query", leave=False,
              dynamic_ncols=True, disable=None) as progress:
        raw = pd.read_sql(query, get_engine(), params={"symbol": symbol})
        progress.update()
    if raw.empty:
        raise ValueError(f"No historical candles for {symbol}; collect data before training")
    return raw


def prepare(symbol="NIFTY"):
    raw = load_historical_data(symbol)
    with tqdm(total=1, desc="Cleaning historical candles", unit="stage", leave=False,
              dynamic_ncols=True, disable=None) as progress:
        data, quality = filter_training_data(raw)
        progress.update()
    data = data.reset_index(drop=True)
    if "interval" in data and data["interval"].nunique() != 1:
        raise ValueError("The breakout classifier requires one candle interval")
    sessions = assign_session_id(data)
    fingerprint = hashlib.sha256(pd.util.hash_pandas_object(data, index=True).values.tobytes())
    files = list((ROOT / "entry_ai/features").glob("*.py")) + [ROOT / "entry_ai/trading_calendar.py",
        ROOT / "entry_ai/decision/price_action.py",
        ROOT / "entry_ai/session_utils.py", ROOT / "entry_ai/data/training_data_filter.py"]
    for source in sorted(files):
        fingerprint.update(source.read_bytes())
    key = fingerprint.hexdigest()
    features = build_causal_features(data, sessions, show_progress=True)
    if not features.index.equals(data.index):
        raise ValueError("Feature generation changed row alignment")
    return raw, features, sessions, quality, key
