"""Append-only raw-event inference; the batch predictor remains the oracle.

CUSUM advances exactly once per feature row. Model scores are immutable after
publication. Only the active session's small decision history is replayed by
the existing policy and episode-deduplication functions; no policy is rewritten.
"""
import numpy as np
import pandas as pd

from entry_ai.evaluation.actionable import regular_session_mask, deduplicate_actionable_events
from entry_ai.features.classification import MODEL_INPUT_FEATURES
from entry_ai.decision.classification_policy import confidence_decisions
from .options_context import align_options_context
from .core import representation, scores


class StreamingPredictor:
    def __init__(self, models):
        self.models = models
        self.count = 0
        self.previous = None
        self.positive = self.negative = 0.
        self.session = None
        self.session_table = None
        self.session_context = None
        self.scored_rows = 0

    def _events(self, frame):
        times = pd.DatetimeIndex(pd.to_datetime(frame.timestamp, utc=True))
        regular = regular_session_mask(times)
        dates = times.tz_convert('Asia/Kolkata').date
        nanos = times.as_unit('ns').asi8
        raw = np.full(len(frame), 2, dtype=np.int8)
        for i, (close, atr) in enumerate(zip(frame.close.to_numpy(float), frame.atr_pct.to_numpy(float))):
            previous = self.previous
            if previous is not None:
                date0, ns0, regular0, close0, atr0 = previous
                if (dates[i] != date0 or nanos[i] - ns0 != 60_000_000_000
                        or not regular[i] or not regular0
                        or not np.isfinite([close, close0, atr0]).all()
                        or min(close, close0, atr0) <= 0):
                    self.positive = self.negative = 0.
                else:
                    change = (close / close0 - 1) / atr0
                    self.positive = max(0., self.positive + change)
                    self.negative = min(0., self.negative + change)
                    if self.positive >= 2.5 or self.negative <= -2.5:
                        raw[i] = 0 if self.positive >= 2.5 else 1
                        self.positive = self.negative = 0.
            self.previous = (dates[i], nanos[i], regular[i], close, atr)
        return raw, times, regular

    def process(self, features, sessions, snapshots, *, start, stop):
        if len(features) < self.count:
            raise ValueError('Feature history cannot shrink')
        offset = self.count
        fresh = features.iloc[offset:].reset_index(drop=True)
        fresh_sessions = np.asarray(sessions)[offset:]
        raw, times, regular = self._events(fresh)
        self.count = len(features)
        # Advance event state through warmup, but never score or emit its rows.
        p = np.flatnonzero(regular & (times >= start) & (times < stop))
        target = fresh.iloc[p].reset_index(drop=True)
        options = align_options_context(target, snapshots, cutoff=stop)
        local = times[p].tz_convert('Asia/Kolkata')
        minute = local.hour * 60 + local.minute
        available = (np.isfinite(target[MODEL_INPUT_FEATURES].to_numpy(float)).all(axis=1)
                     & options.option_context_available.to_numpy(bool)
                     & (minute >= 570) & (minute <= 899))
        context, relative, columns, native = representation(target, options, available, raw[p], 'raw_cusum')
        move, call, r1, r2 = scores(target, relative, columns, native, context,
                                  np.arange(len(p)), *self.models[:3])
        self.scored_rows += int(native.sum())
        table = pd.DataFrame(dict(position=offset + p, timestamp=times[p],
            as_of=times[p] + pd.Timedelta(minutes=1), move_score=move, call_score=call,
            raw_move_score=r1, raw_call_score=r2, native_candidate=native,
            candidate_side=raw[p], causal_side=context.price_action_side.to_numpy(),
            session=fresh_sessions[p]))
        results = []
        # Both policy and dedup reset at session boundaries. Retain all of the
        # current session, including gaps and ineligible bars, for exact reasons.
        for session, chunk in table.groupby('session', sort=False):
            ctx = context.loc[chunk.index]
            if self.session != session:
                self.session = session
                self.session_table = self.session_context = None
            previous_length = 0 if self.session_table is None else len(self.session_table)
            self.session_table = (chunk.copy() if self.session_table is None else
                                  pd.concat([self.session_table, chunk], ignore_index=True))
            self.session_context = (ctx.copy() if self.session_context is None else
                                    pd.concat([self.session_context, ctx], ignore_index=True))
            current = self.session_table
            decisions, reasons, trace = confidence_decisions(
                current.move_score, current.call_score, current.position, current.session,
                self.models[3], context=self.session_context, return_trace=True)
            events, _ = deduplicate_actionable_events(current.timestamp, decisions, horizon_bars=24)
            output = current.iloc[previous_length:].copy()
            output['raw_qualified'] = trace['raw_qualified_decisions'][previous_length:]
            output['decision'] = decisions[previous_length:]
            output['actionable_event'] = events[previous_length:]
            output['reason'] = reasons[previous_length:]
            results.append(output)
        result = pd.concat(results, ignore_index=True) if results else table.assign(
            raw_qualified=pd.Series(dtype='int8'), decision=pd.Series(dtype='int8'),
            actionable_event=pd.Series(dtype='int8'), reason=pd.Series(dtype=object))
        return result.drop(columns='session'), target, relative, options
