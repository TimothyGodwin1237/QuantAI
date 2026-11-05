"""Versioned eligibility of candle sources before causal feature generation.

This module does not clean prices, fill gaps, round timestamps, or infer exchange
holidays. Call it after the existing candle cleaner. Legacy models retain their
original source population; new models may explicitly select the correction.
"""
from collections.abc import Mapping

import pandas as pd


LEGACY = 'legacy_post_feature_minute_grid_v1'
CORRECTED = 'minute_grid_before_features_and_confirmed_mock_exclusion_v1'
CONFIRMED_MOCK_SESSIONS = {
    '2022-04-09': 'https://nsearchives.nseindia.com/content/circulars/CMTR51892.pdf',
}


def resolve_version(metadata):
    """Missing metadata denotes legacy behavior; unknown versions fail closed."""
    if not isinstance(metadata, Mapping):
        raise ValueError('Preprocessing metadata must be a mapping')
    version = metadata.get('preprocessing_version', LEGACY)
    if not isinstance(version, str) or version not in (LEGACY, CORRECTED):
        raise ValueError(f'Unsupported preprocessing version: {version!r}')
    return version


def filter_feature_sources(clean, version):
    """Return admissible source rows and an outcome-independent rejection audit.

    Corrected filtering is prefix invariant: only a row's exact timestamp and an
    exchange-confirmed mock-session calendar decide exclusion. Surviving prices,
    volumes, timestamps, order and gaps remain unchanged. Legacy returns a copy
    with the original indices and content; its exclusion counts are zero.
    """
    version = resolve_version({'preprocessing_version': version})
    report = dict(version=version, off_minute_rows=0, confirmed_mock_rows=0,
                  combined_exclusions=0, rejected_rows=[], mock_sessions={})
    if version == LEGACY:
        return clean.copy(), report
    if 'timestamp' not in clean:
        raise ValueError('Feature sources require timestamp')
    times = pd.DatetimeIndex(pd.to_datetime(clean.timestamp, utc=True))
    if times.hasnans:
        raise ValueError('Feature sources require complete valid timestamps')
    aligned = times.as_unit('ns').asi8 % 60_000_000_000 == 0
    dates = times.tz_convert('Asia/Kolkata').strftime('%Y-%m-%d')
    mock = dates.isin(CONFIRMED_MOCK_SESSIONS)
    excluded = ~aligned | mock
    rejected = []
    for position in excluded.nonzero()[0]:
        reasons = []
        if not aligned[position]:
            reasons.append('OFF_MINUTE_TIMESTAMP')
        if mock[position]:
            reasons.append('CONFIRMED_MOCK_SESSION')
        rejected.append(dict(input_position=int(position), timestamp=times[position].isoformat(),
                             reasons=reasons))
    report.update(off_minute_rows=int((~aligned).sum()), confirmed_mock_rows=int(mock.sum()),
                  combined_exclusions=int(excluded.sum()), rejected_rows=rejected,
                  mock_sessions=dict(CONFIRMED_MOCK_SESSIONS))
    return clean.loc[~excluded].reset_index(drop=True), report
