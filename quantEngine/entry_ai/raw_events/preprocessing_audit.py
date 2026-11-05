"""Independent source-row reconstruction for versioned input verification."""
import numpy as np
import pandas as pd

from entry_ai.features.feature_generator import build_causal_features
from entry_ai.session_utils import assign_session_id
from .preprocessing import LEGACY, resolve_version


def verify_feature_sources(raw, frame, sessions, metadata):
    """Rebuild corrected inputs without calling the production source filter.

    Legacy fingerprints remain enforced by load_dataset. Corrected models also
    require an independent admissibility mask before any shared causal features.
    No source row is rounded, filled, or classified using its future outcomes.
    """
    if resolve_version(metadata) == LEGACY:
        return
    from .workflow_data import clean_candles
    clean, _, _ = clean_candles(raw)
    times = pd.DatetimeIndex(pd.to_datetime(clean.timestamp, utc=True))
    aligned = (times.second == 0) & (times.microsecond == 0) & (times.nanosecond == 0)
    local = times.tz_convert('Asia/Kolkata')
    mock = (local.year == 2022) & (local.month == 4) & (local.day == 9)
    eligible = aligned & ~mock
    report = metadata['preprocessing_report']
    expected = dict(off_minute_rows=int((~aligned).sum()), confirmed_mock_rows=int(mock.sum()),
                    combined_exclusions=int((~eligible).sum()))
    for key, value in expected.items():
        if report[key] != value:
            raise AssertionError(f'Incorrect source rejection accounting: {key}')
    rejected = []
    for position in np.flatnonzero(~eligible):
        reasons = []
        if not aligned[position]:
            reasons.append('OFF_MINUTE_TIMESTAMP')
        if mock[position]:
            reasons.append('CONFIRMED_MOCK_SESSION')
        rejected.append(dict(input_position=int(position), timestamp=times[position].isoformat(), reasons=reasons))
    if report['rejected_rows'] != rejected:
        raise AssertionError('Incorrect rejected source identities')
    clean = clean.loc[eligible].reset_index(drop=True)
    expected_sessions = assign_session_id(clean)
    expected_frame = build_causal_features(clean, expected_sessions, show_progress=True)
    expected_frame['source_cache_position'] = np.arange(len(expected_frame))
    pd.testing.assert_frame_equal(expected_frame, frame, check_exact=True)
    np.testing.assert_array_equal(expected_sessions, sessions)
