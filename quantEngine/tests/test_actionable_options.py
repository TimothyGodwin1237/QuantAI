import json

import joblib
import numpy as np
import pandas as pd
import pytest

from entry_ai.artifacts import digest
from entry_ai.raw_events.options_context import (
    AGGREGATE_COLUMNS, CUTOFF, OPTIONS_FEATURES, QUERY, aggregate_option_rows,
    align_options_context, finalize_snapshots, load_context,
)


def option_rows(timestamp='2023-01-03T04:00:00Z',expiry='2023-01-05',scale=1.):
    rows=[]
    for strike in range(17750,18300,50):
        for side in ('CALL','PUT'):
            rows.append(dict(timestamp=timestamp,expiry_date=expiry,strike=strike,option_type=side,
                open=100.,high=105.,low=97.,close=102. if side=='CALL' else 99.,
                volume=scale*(300 if side=='CALL' else 100),open_interest=1000 if side=='CALL' else 3000))
    return pd.DataFrame(rows)


def test_complete_actual_strike_pairs_have_known_signed_features():
    raw=option_rows(); before=raw.copy(deep=True)
    snapshots=aggregate_option_rows(raw)
    assert snapshots.valid_snapshot.tolist()==[True]
    np.testing.assert_allclose(snapshots[OPTIONS_FEATURES].iloc[0],[.5,-.5,.03])
    pd.testing.assert_frame_equal(raw,before)
    swapped=raw.copy();swapped['option_type']=raw.option_type.map({'CALL':'PUT','PUT':'CALL'})
    np.testing.assert_allclose(aggregate_option_rows(swapped)[OPTIONS_FEATURES],-snapshots[OPTIONS_FEATURES])


def test_pairing_uses_actual_expiry_and_rejects_missing_or_duplicate_contract():
    raw=pd.concat([option_rows(expiry='2023-01-12',scale=4),option_rows(),option_rows(expiry='2022-12-29')],ignore_index=True)
    snapshots=aggregate_option_rows(raw)
    assert snapshots.expiry_date.tolist()==['2023-01-05']
    assert snapshots.selected_rows.iloc[0]==22
    for broken in (option_rows().iloc[:-1],pd.concat([option_rows(),option_rows().iloc[[0]]],ignore_index=True)):
        invalid=aggregate_option_rows(broken)
        assert not invalid.valid_snapshot.any()
        assert invalid[OPTIONS_FEATURES].isna().all().all()
    mismatch=option_rows();mismatch.loc[1,'strike']=19000
    assert not aggregate_option_rows(mismatch).valid_snapshot.any()


@pytest.mark.parametrize('column,value',[('open',0.),('close',np.inf),('low',-1.),('volume',-1),('open_interest',-1),('strike',np.nan)])
def test_invalid_contract_field_invalidates_whole_snapshot(column,value):
    raw=option_rows();raw.loc[0,column]=value
    assert not aggregate_option_rows(raw).valid_snapshot.any()


def test_zero_activity_is_missing_not_invented_neutral_context():
    raw=option_rows();raw['volume']=0
    result=aggregate_option_rows(raw)
    assert not result.valid_snapshot.any()
    assert result[OPTIONS_FEATURES].isna().all().all()


def test_one_complete_extra_bar_lag_and_maximum_two_minute_age():
    snapshots=aggregate_option_rows(option_rows())
    targets=pd.DataFrame({'timestamp':pd.date_range('2023-01-03T04:00:00Z',periods=4,freq='min')},index=[3,7,9,12])
    result=align_options_context(targets,snapshots)
    assert result.index.equals(targets.index)
    assert result.option_context_available.tolist()==[False,True,True,False]
    np.testing.assert_allclose(result.options_age_minutes.iloc[1:3],[1,2])
    assert result.iloc[[0,3]][OPTIONS_FEATURES].isna().all().all()


def test_invalid_latest_snapshot_is_not_skipped_for_older_valid_context():
    raw=pd.concat([option_rows(),option_rows('2023-01-03T04:01:00Z').iloc[:-1]],ignore_index=True)
    snapshots=aggregate_option_rows(raw)
    result=align_options_context(pd.Series(pd.to_datetime(['2023-01-03T04:02Z'],utc=True)),snapshots)
    assert not result.option_context_available.any()
    assert result.options_source_timestamp.iloc[0]==pd.Timestamp('2023-01-03T04:01Z')


def test_future_rows_or_labels_do_not_change_prefix_and_no_overnight_fill():
    first=option_rows('2023-01-03T09:29:00Z')
    second=option_rows('2023-01-04T03:45:00Z')
    snapshots=aggregate_option_rows(pd.concat([first,second],ignore_index=True))
    targets=pd.DataFrame({'timestamp':pd.to_datetime(['2023-01-03T09:30Z','2023-01-04T03:45Z','2023-01-04T03:46Z'],utc=True)})
    result=align_options_context(targets,snapshots)
    assert result.option_context_available.tolist()==[True,False,True]
    prefix=align_options_context(targets.iloc[:1],aggregate_option_rows(first))
    pd.testing.assert_frame_equal(result.iloc[:1],prefix)
    changed=pd.concat([first,second],ignore_index=True);changed.loc[22:,'volume']=0
    targets['future_label']=[0,1,0]
    later=align_options_context(targets,aggregate_option_rows(changed))
    pd.testing.assert_frame_equal(result.iloc[:1],later.iloc[:1])


def test_close_timestamp_or_subminute_snapshot_fails_regular_open_contract():
    for timestamp in ('2023-01-03T10:00:00Z','2023-01-03T04:00:30Z'):
        result=aggregate_option_rows(option_rows(timestamp))
        assert not result.valid_snapshot.any()
    snapshots=aggregate_option_rows(option_rows('2023-01-03T09:59:00Z'))
    result=align_options_context(pd.Series(pd.to_datetime(['2023-01-03T10:00:00Z'],utc=True)),snapshots)
    assert not result.option_context_available.any()


def test_rejects_2026_targets_and_snapshot_or_tampered_cached_features():
    with pytest.raises(ValueError,match='2020-2025'):
        aggregate_option_rows(option_rows('2026-01-02T04:00:00Z',expiry='2026-01-08'))
    snapshots=aggregate_option_rows(option_rows())
    with pytest.raises(ValueError,match='2026'):
        align_options_context(pd.Series([CUTOFF]),snapshots)
    snapshots.loc[0,OPTIONS_FEATURES[0]]=1.
    with pytest.raises(AssertionError):
        align_options_context(pd.Series(pd.to_datetime(['2023-01-03T04:01Z'],utc=True)),snapshots)


def test_expired_or_missing_expiry_is_missing_even_with_complete_pairs():
    for expiry in ('2022-12-29',None):
        assert not aggregate_option_rows(option_rows(expiry=expiry)).valid_snapshot.any()


def test_empty_alignment_and_monotonicity_contract():
    empty=pd.DataFrame(columns=AGGREGATE_COLUMNS)
    snapshots=finalize_snapshots(empty)
    result=align_options_context(pd.Series([],dtype='datetime64[ns, UTC]'),snapshots)
    assert result.empty
    times=pd.Series(pd.to_datetime(['2023-01-03T04:02Z','2023-01-03T04:01Z'],utc=True))
    with pytest.raises(ValueError,match='chronological'):
        align_options_context(times,aggregate_option_rows(option_rows()))


def test_sql_uses_raw_levels_actual_contracts_and_exclusive_cutoff():
    assert 'timestamp<:cutoff' in QUERY and 'timestamp>=:start' in QUERY
    assert 'GROUP BY timestamp,expiry_date,strike' in QUERY
    assert 'change_in_oi' not in QUERY and 'spot_return' not in QUERY


def test_cache_missing_completion_marker_is_not_success(tmp_path):
    joblib.dump(aggregate_option_rows(option_rows()),tmp_path/'options_context.joblib')
    with pytest.raises(FileNotFoundError):
        load_context(tmp_path)
    (tmp_path/'options_context.json').write_text(json.dumps({'status':'incomplete'}))
    with pytest.raises(ValueError,match='incomplete'):
        load_context(tmp_path)
