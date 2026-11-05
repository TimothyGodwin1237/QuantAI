import numpy as np
import pandas as pd
import pytest

from entry_ai.raw_events.streaming_features import FeatureHistory
from entry_ai.raw_events.workflow_data import regenerate_features_with_audit
from entry_ai.raw_events.preprocessing import CORRECTED, LEGACY
from tests.test_higher_timeframe_features import candles


@pytest.mark.parametrize('version', [LEGACY, CORRECTED])
def test_cached_source_processing_matches_complete_prefix_exactly(version):
    frame = candles(('2022-04-08', '2022-04-09', '2022-04-11')).drop(columns='atr_14')
    frame['is_muhurat'] = False
    frame.loc[80, 'timestamp'] += pd.Timedelta(seconds=1)
    frame.loc[82, 'is_muhurat'] = True
    frame.loc[83, 'low'] = frame.loc[83, 'high'] + 1
    frame.loc[84, 'volume'] = -1
    # Missing minute, zero and positive volume, partial HTF buckets, mock date.
    frame = frame.drop(index=85).reset_index(drop=True)
    frame.loc[300:, 'volume'] = np.arange(len(frame)-300) * 100
    history = FeatureHistory(version)
    begin = 0
    for end in [1, 14, 15, 83, 120, 150, 240, 280, len(frame)]:
        actual, sessions, rejected = history.append(frame.iloc[begin:end].to_dict('records'))
        expected = regenerate_features_with_audit(frame.iloc[:end], preprocessing_version=version, show_progress=False)
        pd.testing.assert_frame_equal(actual, expected[0], check_exact=True)
        pd.testing.assert_series_equal(sessions, expected[1], check_exact=True)
        assert rejected == {pd.Timestamp(item['timestamp']):item['reasons'] for item in expected[-1]['rejected_rows']}
        begin = end
    assert history.append([])[0] is history.features


def test_empty_excluded_prefix_does_not_create_features():
    data = candles(('2022-04-09',)).drop(columns='atr_14').to_dict('records')
    history = FeatureHistory(CORRECTED)
    frame, sessions, rejected = history.append(data)
    assert frame.empty and sessions.empty and len(rejected) == len(data)
