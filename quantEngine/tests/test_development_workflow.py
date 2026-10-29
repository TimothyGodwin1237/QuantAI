"""Chronology and protocol regression tests; no outcomes tune the holdout."""
from pathlib import Path
import inspect
import numpy as np
import pandas as pd
import pytest
from entry_ai.raw_events.workflow_config import PROTOCOL,DATA_ROOT
from entry_ai.raw_events.workflow_data import assert_window,development_periods,stamp,CANDLE_QUERY
from entry_ai.raw_events.models import calibrate
from entry_ai.raw_events.independent import independent_calibration,subset_check
from entry_ai.raw_events.options_context import finalize_snapshots,align_options_context
from entry_ai.raw_events.workflow_verify import frozen_integrity
from entry_ai.raw_events.common import atomic_json
from entry_ai.raw_events.prediction import predict_frame
from tests.test_actionable_options import option_rows

def test_training_cutoff_is_exclusive_ist_and_query_is_bounded():
    assert_window(['2025-12-31T18:29:00Z'],'2020-01-01','2026-01-01')
    with pytest.raises(ValueError):assert_window(['2025-12-31T18:30:00Z'],'2020-01-01','2026-01-01')
    assert 'timestamp>=:start AND timestamp<:cutoff' in CANDLE_QUERY
    assert DATA_ROOT.parts[-2:]==('artifacts','entry_ai')

def test_boundary_purge_and_development_years():
    times=pd.to_datetime(['2024-12-31T17:59Z','2024-12-31T18:00Z','2025-01-01T04:00Z',
        '2025-06-30T18:00Z','2025-07-01T04:00Z','2025-12-31T09:00Z'],utc=True)
    frame=pd.DataFrame({'timestamp':times})
    parts,bounds=development_periods(frame,np.ones(len(frame),bool))
    assert parts['fit'].tolist()==[0]
    assert parts['cal'].tolist()==[2]
    assert parts['selection'].tolist()==[4,5]
    assert bounds['fit'][0]==stamp('2020-01-01')
    with pytest.raises(ValueError):
        development_periods(pd.DataFrame({'timestamp':pd.to_datetime(['2026-01-02'],utc=True)}),np.ones(1,bool))

def test_stage2_mapping_is_fitted_on_q1_only_and_audited_independently():
    times=pd.date_range('2025-01-02',periods=180,freq='h',tz='Asia/Kolkata').append(
        pd.date_range('2025-04-02',periods=180,freq='h',tz='Asia/Kolkata'))
    y=np.tile([0,1],180);scores=np.where(y,.64,.38)
    mapping=calibrate(scores,y,times,'stage2',refit_on_audit=False)
    altered=scores.copy();altered[180:]=np.linspace(.15,.9,180)
    changed=calibrate(altered,y,times,'stage2',refit_on_audit=False)
    assert mapping['intercept']==mapping['mapping_intercept']==changed['intercept']
    subset_check(mapping,independent_calibration(scores,y,times,'stage2',refit_on_audit=False))

def test_options_2026_requires_explicit_evaluation_cutoff_and_keeps_lag():
    from entry_ai.raw_events.options_context import aggregate_option_rows
    snapshots=aggregate_option_rows(option_rows('2025-01-02T04:00Z','2025-01-09'))
    snapshots['timestamp']=pd.to_datetime(['2026-01-02T04:00Z'],utc=True)
    snapshots['expiry_date']='2026-01-08'
    with pytest.raises(ValueError):finalize_snapshots(snapshots)
    snapshots=finalize_snapshots(snapshots,cutoff=stamp('2027-01-01'))
    times=pd.Series(pd.to_datetime(['2026-01-02T04:00Z','2026-01-02T04:01Z'],utc=True))
    with pytest.raises(ValueError):align_options_context(times,snapshots)
    aligned=align_options_context(times,snapshots,cutoff=stamp('2027-01-01'))
    assert aligned.option_context_available.tolist()==[False,True]

def test_no_label_or_fit_functions_in_shared_predictor():
    source=inspect.getsource(predict_frame)
    for forbidden in ('outcome_labels(', 'label_breakouts(', '.fit(', 'read_csv('):assert forbidden not in source
    assert PROTOCOL['primary_label']['horizon']==24
    assert PROTOCOL['stage1_parameters']['n_estimators']==180
    assert PROTOCOL['policy_grid']=={'move_threshold':[.5,.6],'side_quantile':[0.,.5,.75,.9],
        'side_floor':.55,'minimum_margin':.1,'cooldown':24,'confirmation':1}

def test_evaluation_checks_freeze_before_query(monkeypatch,tmp_path):
    from entry_ai.raw_events import replay
    touched=[]
    monkeypatch.setattr(replay,'build_dataset',lambda *a,**k:touched.append(True))
    with pytest.raises((ValueError,FileNotFoundError)):
        replay.replay(tmp_path/'unfrozen')
    assert not touched

def test_invalid_volume_is_excluded_without_changing_prices_or_filling_gaps():
    from entry_ai.raw_events.workflow_data import clean_candles
    frame=pd.DataFrame({'timestamp':pd.date_range('2025-01-02T04:00Z',periods=3,freq='min'),
        'open':[10.,10.,10.],'high':[11.,11.,11.],'low':[9.,9.,9.],'close':[10.5,10.5,10.5],
        'volume':[0.,-1.,0.]})
    clean,_,rejected=clean_candles(frame)
    assert len(rejected)==1 and len(clean)==2
    assert clean.timestamp.iloc[1]-clean.timestamp.iloc[0]==pd.Timedelta(minutes=2)
    np.testing.assert_array_equal(clean.close,[10.5,10.5])
