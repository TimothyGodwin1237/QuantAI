import numpy as np
import pandas as pd
import pytest

from entry_ai.features.classification import MODEL_INPUT_FEATURES
from entry_ai.features.setup_relative import SETUP_RELATIVE_SOURCE_FEATURES
from entry_ai.decision.classification_policy import ConfidencePolicy
from entry_ai.raw_events.events import cusum_events
from entry_ai.raw_events.prediction import predict_frame
from entry_ai.raw_events.streaming_prediction import StreamingPredictor
from entry_ai.raw_events.options_context import AGGREGATE_COLUMNS


class Model:
    def __init__(self):
        self.rows = 0

    def predict_proba(self, frame):
        self.rows += len(frame)
        # Deterministic, varying confidence; no fitting/data/outcomes involved.
        score = .7 + .2 * np.sin(np.asarray(frame.iloc[:, 0], float))
        return np.column_stack([1-score, score])


def fixture():
    times = pd.date_range('2025-01-24T03:45Z', periods=376, freq='min').append(
        pd.date_range('2025-01-27T03:45Z', periods=376, freq='min'))
    times = times.delete([80, 390])  # intraday gaps and a weekend/session boundary
    n = len(times)
    f = pd.DataFrame(1., index=np.arange(n), columns=list(dict.fromkeys(
        MODEL_INPUT_FEATURES + SETUP_RELATIVE_SOURCE_FEATURES)))
    f['timestamp'] = times
    f['close'] = 22000 * np.exp(.002 * np.sin(np.arange(n)/7))
    f['atr_pct'] = .00012
    f['opening_low_atr'] = 2.
    f['price_action_side'] = 2
    f['price_action_strength'] = 1.
    f.loc[[0, 50, 77], 'atr_pct'] = np.nan
    opts = pd.DataFrame(1., index=np.arange(n), columns=AGGREGATE_COLUMNS)
    opts['timestamp'] = times
    opts['expiry_date'] = '2025-01-30'
    for name, count in [('selected_rows', 22), ('call_rows', 11), ('put_rows', 11),
                        ('strike_count', 11), ('paired_strikes', 11), ('valid_rows', 22)]:
        opts[name] = count
    opts.loc[20:22, 'valid_rows'] = 0  # invalid latest snapshot must not be skipped
    opts = opts.drop(index=[40, 41, 42]).reset_index(drop=True)
    sessions = pd.Series(times.tz_convert('Asia/Kolkata').day)
    return f, sessions, opts


@pytest.mark.parametrize('chunk_size', [1, 17, 128, 1024])
@pytest.mark.parametrize('confirmation', [1, 2])
def test_stream_matches_batch_with_gaps_sessions_missing_options_and_confirmation(chunk_size, confirmation):
    frame, sessions, options = fixture()
    policy = ConfidencePolicy(.5, .55, .55, minimum_direction_margin=.1,
        direction_source='price_action', cooldown_bars=24, confirmation_bars=confirmation,
        reversal_cooldown_bars=12)
    models = (Model(), Model(), {'calibration': {'stage1': {}, 'stage2': {}}}, policy)
    start, stop = frame.timestamp.iloc[18], pd.Timestamp('2026-01-01', tz='UTC')
    reference = predict_frame(frame, sessions, options, models, start=start, stop=stop)[0]
    before = models[0].rows
    stream = StreamingPredictor(models)
    results = []
    for end in list(range(chunk_size, len(frame), chunk_size)) + [len(frame)]:
        # Only snapshots that could have arrived in the elapsed prefix.
        snapshot = options.loc[options.timestamp <= frame.timestamp.iloc[end-1]]
        results.append(stream.process(frame.iloc[:end], sessions.iloc[:end], snapshot,
                                      start=start, stop=stop)[0])
    actual = pd.concat(results, ignore_index=True)
    pd.testing.assert_frame_equal(actual[reference.columns], reference, check_dtype=False, check_exact=True)
    assert models[0].rows-before == stream.scored_rows == int(reference.native_candidate.sum())
    assert len(stream.session_table) <= 375


def test_event_state_is_exact_across_arbitrary_boundaries_and_no_future_atr():
    frame, _, _ = fixture()
    stream = StreamingPredictor(None)
    actual = np.concatenate([stream._events(frame.iloc[i:i+11])[0] for i in range(0, len(frame), 11)])
    np.testing.assert_array_equal(actual, cusum_events(frame)[0])


def test_history_cannot_shrink():
    stream = StreamingPredictor(None)
    stream.count = 3
    with pytest.raises(ValueError, match='shrink'):
        stream.process(pd.DataFrame(), [], None, start=None, stop=None)
