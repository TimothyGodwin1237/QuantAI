"""Cache immutable source eligibility while preserving exact batch indicators.

Cleaning depends only on each candle, with duplicate ordering already enforced
by CandleHistory. Recursive/rolling indicators still use the original complete
prefix: truncating an EMA/ADX warmup would change the frozen model inputs.
"""
import numpy as np
import pandas as pd

from entry_ai.features.feature_generator import build_causal_features
from entry_ai.session_utils import assign_session_id
from .workflow_data import clean_candles
from .preprocessing import filter_feature_sources, resolve_version


class FeatureHistory:
    def __init__(self, version):
        self.version = resolve_version({'preprocessing_version': version})
        self.received = 0
        self.clean = None
        self.features = pd.DataFrame()
        self.sessions = pd.Series(dtype='int64')
        self.rejected = {}

    def append(self, rows):
        if not rows:
            return self.features, self.sessions, self.rejected
        raw = pd.DataFrame(rows)
        clean, _, _ = clean_candles(raw)
        clean, audit = filter_feature_sources(clean, self.version)
        self.received += len(raw)
        self.rejected.update({pd.Timestamp(item['timestamp']): item['reasons'] for item in audit['rejected_rows']})
        if clean.empty:
            return self.features, self.sessions, self.rejected
        # clean_candles resets surviving indices in both source versions.
        self.clean = clean if self.clean is None else pd.concat(
            [self.clean, clean], ignore_index=True)
        sessions = assign_session_id(self.clean)
        features = build_causal_features(self.clean, sessions, show_progress=False)
        times = pd.DatetimeIndex(pd.to_datetime(features.timestamp, utc=True))
        grid = times.as_unit('ns').asi8 % 60_000_000_000 == 0
        features['source_cache_position'] = np.arange(len(features))
        self.features = features.loc[grid].reset_index(drop=True)
        self.sessions = sessions.loc[grid].reset_index(drop=True)
        return self.features, self.sessions, self.rejected
