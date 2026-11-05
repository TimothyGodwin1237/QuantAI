import numpy as np
import pandas as pd
import pytest

from entry_ai.raw_events.preprocessing import CORRECTED,filter_feature_sources
from entry_ai.raw_events.workflow_data import clean_candles,regenerate_features_with_audit,assert_window


def candles(start='2021-09-13 09:15',periods=160):
    t=pd.date_range(start,periods=periods,freq='min',tz='Asia/Kolkata')
    close=17000+np.sin(np.arange(periods)/5)*8+np.arange(periods)*.02
    return pd.DataFrame(dict(timestamp=t,open=close-.1,high=close+1,low=close-1,close=close,
        volume=np.zeros(periods),symbol='NIFTY',token='13',interval='ONE_MINUTE',is_muhurat=False))


def test_rejected_off_minute_spike_cannot_contaminate_later_features():
    base=candles()
    spike=base.iloc[[50]].copy();spike['timestamp']+=pd.Timedelta(seconds=1)
    spike[['open','high','low','close']]=20000.
    dirty=pd.concat([base,spike],ignore_index=True).sort_values('timestamp').reset_index(drop=True)
    expected=regenerate_features_with_audit(base,preprocessing_version=CORRECTED,show_progress=False)
    actual=regenerate_features_with_audit(dirty,preprocessing_version=CORRECTED,show_progress=False)
    pd.testing.assert_frame_equal(actual[0],expected[0])
    assert actual[5]['off_minute_rows']==1


def test_confirmed_mock_removed_but_legitimate_special_saturday_preserved():
    data=pd.concat([candles('2022-04-09 11:15',30),candles('2025-02-01 09:15',30)],ignore_index=True)
    clean,_,_=clean_candles(data)
    cleaned,report=filter_feature_sources(clean,CORRECTED)
    assert len(cleaned)==30
    assert cleaned.timestamp.dt.strftime('%Y-%m-%d').eq('2025-02-01').all()
    assert report['confirmed_mock_rows']==30


def test_rule_does_not_silently_exclude_other_saturdays_or_nonzero_volume():
    data=candles('2021-11-13 09:15',30);data['volume']=123456
    clean,_,_=clean_candles(data)
    cleaned,report=filter_feature_sources(clean,CORRECTED)
    pd.testing.assert_frame_equal(cleaned,data)
    assert report['combined_exclusions']==0


def test_development_window_rejects_2026_sources():
    with pytest.raises(ValueError,match='escaped its declared exclusive date bounds'):
        assert_window(candles('2026-01-01 09:15',30).timestamp,'2020-01-01','2026-01-01')


def test_cleaning_does_not_round_malformed_bar_into_an_existing_candle():
    data=candles(periods=30)
    data.loc[10,'timestamp']+=pd.Timedelta(seconds=1)
    clean,_,_=clean_candles(data)
    cleaned,_=filter_feature_sources(clean,CORRECTED)
    assert len(cleaned)==29
    assert not (cleaned.timestamp==pd.Timestamp('2021-09-13 09:25',tz='Asia/Kolkata')).any()


def test_causal_prefix_invariance_of_cleaning_and_features():
    full=candles();dirty=full.iloc[[80]].copy();dirty.timestamp+=pd.Timedelta(seconds=1)
    full=pd.concat([full,dirty],ignore_index=True).sort_values('timestamp').reset_index(drop=True)
    prefix=full.loc[full.timestamp<=pd.Timestamp('2021-09-13 11:00',tz='Asia/Kolkata')].copy()
    all_features=regenerate_features_with_audit(full,preprocessing_version=CORRECTED,show_progress=False)[0]
    prefix_features=regenerate_features_with_audit(prefix,preprocessing_version=CORRECTED,show_progress=False)[0]
    pd.testing.assert_frame_equal(all_features.iloc[:len(prefix_features)].reset_index(drop=True),prefix_features)
