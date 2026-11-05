"""Performance adapter for the same frozen models, features and decision rules.

Existing source-bound batch/runtime modules stay untouched for saved-model
verification. This adapter adds transport state only, never fits or labels data.
"""
from dataclasses import asdict
from time import perf_counter
import numpy as np
import pandas as pd
from sqlalchemy import text

from entry_ai.data.database import get_engine
from .runtime import DevelopmentPipeline as ReferencePipeline
from .workflow_data import stamp, assert_window
from .workflow_config import START, EVALUATION_END
from .options_context import QUERY, finalize_snapshots
from .preprocessing import LEGACY
from .streaming_prediction import StreamingPredictor
from .streaming_features import FeatureHistory


class OptionReader:
    """One connection pool per worker; each bounded read has a fresh transaction."""
    def __init__(self):
        self.engine = None

    def __call__(self, start, stop):
        if not stamp(START) <= stamp(start) < stamp(stop) <= stamp(EVALUATION_END):
            raise ValueError('Invalid market query bounds')
        if self.engine is None:
            self.engine = get_engine()
        with self.engine.connect() as connection, connection.begin():
            connection.execute(text('SET TRANSACTION READ ONLY'))
            connection.execute(text("SET LOCAL statement_timeout='300s'"))
            frame = pd.read_sql(text(QUERY), connection, params={
                'start': stamp(start).to_pydatetime(), 'cutoff': stamp(stop).to_pydatetime()})
        assert_window(frame.timestamp, start, stop)
        return frame

    def close(self):
        if self.engine is not None:
            self.engine.dispose()
            self.engine = None


class DevelopmentPipeline(ReferencePipeline):
    def __init__(self, directory, seed, *, option_reader=None):
        super().__init__(directory, seed)  # All original integrity checks remain.
        self.predictor = StreamingPredictor(self.models)
        self.feature_history = FeatureHistory(self.preprocessing_version)
        self.option_reader = option_reader or OptionReader()
        self.timings = dict(features=0., options=0., prediction=0., output=0., batches=0)

    def close(self):
        close = getattr(self.option_reader, 'close', None)
        if close is not None:
            close()

    def process_closed_candles(self, rows):
        if not rows:
            return []
        for row in rows:
            ts = pd.Timestamp(row['timestamp'])
            if ts.tzinfo is None or not self.start <= ts < self.stop:
                raise ValueError('Requested replay date is outside the model supported range')
        incoming = self.append(rows)
        if self.replay_start is None:
            self.replay_start = incoming[0]['timestamp']
        begin = perf_counter()
        features, sessions, excluded = self.feature_history.append(
            self.history[self.feature_history.received:])
        self.timings['features'] += perf_counter() - begin
        lookup = {}
        fit = self.models[2]
        if not features.empty:
            begin = perf_counter()
            start = incoming[0]['timestamp'] - pd.Timedelta(minutes=2) if self.options_until is None else self.options_until
            stop = incoming[-1]['timestamp'] + pd.Timedelta(minutes=1)
            additions = finalize_snapshots(self.option_reader(start, stop), cutoff=self.stop)
            self.snapshots = additions if self.snapshots is None else pd.concat([self.snapshots, additions], ignore_index=True)
            self.options_until = stop
            self.timings['options'] += perf_counter() - begin
            begin = perf_counter()
            table, target, relative, options = self.predictor.process(
                features, sessions, self.snapshots, start=self.replay_start, stop=self.stop)
            # Convert each feature row once; repeated .iloc per feature was costly.
            move_values = target[fit['move_features']].to_numpy(float)
            direction_values = relative[fit['direction_features']].to_numpy(float)
            for i, record in enumerate(table.itertuples(index=False)):
                lookup[record.timestamp] = (record, move_values[i], direction_values[i], options.iloc[i])
            # Alignment can only use the preceding one/two minutes. Retain the
            # boundary snapshots, including invalid ones (never resurrect stale data).
            self.snapshots = self.snapshots.loc[
                self.snapshots.timestamp >= incoming[-1]['timestamp'] - pd.Timedelta(minutes=2)
            ].reset_index(drop=True)
            self.timings['prediction'] += perf_counter() - begin
        begin = perf_counter()
        outputs = []
        policy = asdict(self.models[3])
        for row in incoming:
            ts = row['timestamp']
            found = lookup.get(ts)
            record = found[0] if found is not None else None
            ready = record is not None and record.native_candidate
            signal = ['CALL', 'PUT', 'NO_TRADE'][int(record.actionable_event)] if record is not None else 'NO_TRADE'
            move = float(record.move_score) if ready else None
            call = float(record.call_score) if ready else None
            rejected = excluded.get(ts, [])
            reason = ('EXCLUDED_FEATURE_SOURCE' if rejected else str(record.reason) if ready
                      else 'INELIGIBLE_RAW_EVENT_OR_MISSING_CONTEXT')
            trace = dict(input_timestamp=ts.isoformat(),
                input={k: v.isoformat() if isinstance(v, pd.Timestamp) else v for k, v in row.items()},
                feature_generation={'status': 'excluded' if rejected else 'ready' if ready else 'ineligible'},
                stage1={'status': 'executed' if ready else 'skipped', 'output': [move] if ready else None},
                stage2={'status': 'executed' if ready else 'skipped', 'output': [call] if ready else None,
                        'learner_target': 'SETUP_CONTINUATION', 'direction_architecture': 'raw_event_v2', 'output_class': 'CALL'},
                policy={'parameters': policy.copy(), 'reason': reason,
                        'output': [int(record.actionable_event)] if record is not None else [2]},
                final_signal=signal, final_signal_source='raw_event_confidence_decisions')
            if self.preprocessing_version != LEGACY:
                trace['source_eligibility'] = dict(preprocessing_version=self.preprocessing_version,
                    status='excluded' if rejected else 'eligible', reasons=rejected)
            if found is not None:
                _, mv, dv, option = found
                trace['feature_generation'].update(
                    model_input_features={k: float(v) if np.isfinite(v) else None for k, v in zip(fit['move_features'], mv)},
                    direction_input_features={k: float(v) if np.isfinite(v) else None for k, v in zip(fit['direction_features'], dv)},
                    candidate_eligible=bool(ready), research_event_side=int(record.candidate_side),
                    lagged_option_context_available=bool(option.option_context_available),
                    options_source_timestamp=None if pd.isna(option.options_source_timestamp) else option.options_source_timestamp.isoformat())
            item = {k: row[k] for k in ('open', 'high', 'low', 'close', 'volume', 'symbol')}
            item.update(timestamp=ts.isoformat(), as_of=(ts + pd.Timedelta(minutes=1)).isoformat(),
                ai_signal=signal, move_score=move, call_score=call, put_score=None if call is None else 1-call,
                reason=reason, signal_source='RAW_EVENT_PIPELINE', model_name=self.run_id, pipeline_trace=trace)
            outputs.append(item)
        self.timings['output'] += perf_counter() - begin
        self.timings['batches'] += 1
        return outputs
