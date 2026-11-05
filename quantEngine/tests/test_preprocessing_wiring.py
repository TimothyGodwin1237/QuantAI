"""Integration tests for the prepared versioned preprocessing wiring patch."""
from pathlib import Path
import json
import numpy as np
import pandas as pd
import pytest

from entry_ai.raw_events.preprocessing import LEGACY,CORRECTED
from entry_ai.features.feature_generator import build_causal_features
from entry_ai.session_utils import assign_session_id
from entry_ai.decision.classification_policy import ConfidencePolicy


def sources(include_off_minute=True):
    dates=['2022-04-08','2022-04-09','2022-04-11']
    times=pd.DatetimeIndex([])
    parts=[pd.date_range(day+' 09:15',periods=80,freq='min',tz='Asia/Kolkata') for day in dates]
    times=parts[0].append(parts[1:])
    prices=np.arange(len(times),dtype=float)*.1+100
    prices[80:160]+=8000
    raw=pd.DataFrame(dict(timestamp=times,open=prices,high=prices+2,low=prices-2,
                          close=prices+.5,volume=np.zeros(len(times)),symbol='NIFTY',interval='ONE_MINUTE',is_muhurat=False))
    if include_off_minute:
        extra=raw.iloc[[20]].copy()
        extra.timestamp=extra.timestamp+pd.Timedelta(seconds=15)
        extra['high']=99999.
        raw=pd.concat([raw,extra]).sort_values('timestamp').reset_index(drop=True)
    return raw


def old_features(raw):
    from entry_ai.raw_events.workflow_data import clean_candles
    clean,_,_=clean_candles(raw)
    sessions=assign_session_id(clean)
    features=build_causal_features(clean,sessions)
    grid=pd.DatetimeIndex(features.timestamp).as_unit('ns').asi8%60_000_000_000==0
    features['source_cache_position']=np.arange(len(features))
    return features.loc[grid].reset_index(drop=True),sessions.loc[grid].reset_index(drop=True)


def test_public_default_preserves_legacy_five_results_and_fingerprints():
    from entry_ai.raw_events.workflow_data import regenerate_features
    raw=sources()
    expected,expected_sessions=old_features(raw)
    result=regenerate_features(raw,show_progress=False)
    assert len(result)==5
    pd.testing.assert_frame_equal(result[0],expected)
    pd.testing.assert_series_equal(result[1],expected_sessions)
    assert result[4]==1
    assert np.diff(result[0].source_cache_position).max()==2


def test_corrected_feature_path_excludes_before_indicators_and_is_prefix_invariant():
    from entry_ai.raw_events.workflow_data import regenerate_features_with_audit
    raw=sources()
    grid=pd.DatetimeIndex(raw.timestamp).as_unit('ns').asi8%60_000_000_000==0
    actual_day=raw.timestamp.dt.strftime('%Y-%m-%d')!='2022-04-09'
    expected_sources=raw.loc[grid&actual_day].reset_index(drop=True)
    expected=build_causal_features(expected_sources,assign_session_id(expected_sources))
    expected['source_cache_position']=np.arange(len(expected))
    result=regenerate_features_with_audit(raw,preprocessing_version=CORRECTED,show_progress=False)
    pd.testing.assert_frame_equal(result[0],expected)
    assert result[4]==1
    assert result[5]['combined_exclusions']==81
    prefix=raw[raw.timestamp<=raw.timestamp.iloc[-10]]
    partial=regenerate_features_with_audit(prefix,preprocessing_version=CORRECTED,show_progress=False)[0]
    pd.testing.assert_frame_equal(partial,result[0].iloc[:len(partial)])


def test_load_dataset_uses_saved_version_and_checks_audit_report(monkeypatch,tmp_path):
    from entry_ai.raw_events import workflow_data as data
    raw=sources()
    features,sessions,*tail=data.regenerate_features_with_audit(raw,preprocessing_version=CORRECTED,show_progress=False)
    metadata={'preprocessing_version':CORRECTED,'preprocessing_report':tail[-1],
              'start':'2022-01-01','stop_exclusive':'2023-01-01',
              'features_sha256':data.frame_fingerprint(features),'sessions_sha256':data.frame_fingerprint(sessions.to_frame())}
    monkeypatch.setattr(data,'load_market_inputs',lambda directory:(raw,None,metadata))
    loaded=data.load_dataset(tmp_path)[0]
    pd.testing.assert_frame_equal(loaded,features)
    metadata['preprocessing_report']={**metadata['preprocessing_report'],'combined_exclusions':0}
    with pytest.raises(ValueError,match='accounting differs'):
        data.load_dataset(tmp_path)


@pytest.mark.parametrize('prefix_version,explicit,expected',[(None,None,CORRECTED),(LEGACY,None,LEGACY),
                                                            (CORRECTED,None,CORRECTED),(None,LEGACY,LEGACY)])
def test_dataset_creation_inherits_prefix_or_uses_corrected_default(monkeypatch,tmp_path,prefix_version,explicit,expected):
    from entry_ai.raw_events import workflow_data as data
    monkeypatch.setattr(data,'DATA_ROOT',tmp_path)
    raw=sources(False)
    empty_options=pd.DataFrame(columns=data.AGGREGATE_COLUMNS)
    prefix=None
    if prefix_version is not None:
        prefix=tmp_path/'parent'/'inputs';prefix.mkdir(parents=True)
        meta={} if prefix_version==LEGACY else {'preprocessing_version':prefix_version}
        (prefix/'dataset.json').write_text(json.dumps(meta))
        monkeypatch.setattr(data,'load_market_inputs',lambda _: (raw,empty_options,meta))
    monkeypatch.setattr(data,'read_market',lambda start,stop,query=data.CANDLE_QUERY:raw if query==data.CANDLE_QUERY else empty_options)
    class Captured(Exception):pass
    captured=[]
    def prepare(*args,**kwargs):
        captured.append(kwargs['preprocessing_version'])
        raise Captured()
    monkeypatch.setattr(data,'regenerate_features_with_audit',prepare)
    with pytest.raises(Captured):
        data.build_dataset(tmp_path/'new'/'inputs','2020-01-01','2025-01-01',prefix=prefix,preprocessing_version=explicit)
    assert captured==[expected]


def test_resume_and_prefix_cannot_silently_change_preprocessing(monkeypatch,tmp_path):
    from entry_ai.raw_events import workflow_data as data
    monkeypatch.setattr(data,'DATA_ROOT',tmp_path)
    existing=tmp_path/'existing';existing.mkdir()
    meta={'start':'2020-01-01','stop_exclusive':'2025-01-01','files':{}}
    (existing/'dataset.json').write_text(json.dumps(meta))
    monkeypatch.setattr(data,'read_market',lambda *a,**k:pytest.fail('No query before version validation'))
    assert data.build_dataset(existing,'2020-01-01','2025-01-01')==existing.resolve()
    with pytest.raises(ValueError,match='version changed'):
        data.build_dataset(existing,'2020-01-01','2025-01-01',preprocessing_version=CORRECTED)
    with pytest.raises(ValueError,match='inherit'):
        data.build_dataset(tmp_path/'new','2020-01-01','2025-01-01',prefix=existing,preprocessing_version=CORRECTED)


def runtime_instance(version):
    from entry_ai.raw_events.runtime import DevelopmentPipeline
    runtime=DevelopmentPipeline.__new__(DevelopmentPipeline)
    runtime.preprocessing_version=version
    runtime.history=[];runtime.last_timestamp=None;runtime.replay_start=None
    runtime.snapshots=None;runtime.options_until=None;runtime.run_id='fixture'
    runtime.start=pd.Timestamp('2020-01-01',tz='Asia/Kolkata')
    runtime.stop=pd.Timestamp('2025-01-01',tz='Asia/Kolkata')
    runtime.models=(None,None,{'move_features':[],'direction_features':[]},ConfidencePolicy(.5,.55,.55))
    return runtime


def test_runtime_handles_entirely_excluded_history_without_model_or_option_query(monkeypatch):
    from entry_ai.raw_events import runtime as module
    runtime=runtime_instance(CORRECTED)
    monkeypatch.setattr(module,'read_market',lambda *a,**k:pytest.fail('Excluded history must not query options'))
    monkeypatch.setattr(module,'predict_frame',lambda *a,**k:pytest.fail('Excluded history must not call models'))
    rows=sources(False).iloc[80:83].to_dict('records')
    outputs=runtime.process_closed_candles(rows)
    assert len(outputs)==3
    assert all(row['ai_signal']=='NO_TRADE' and row['reason']=='EXCLUDED_FEATURE_SOURCE' for row in outputs)
    assert all(row['pipeline_trace']['source_eligibility']['reasons']==['CONFIRMED_MOCK_SESSION'] for row in outputs)


@pytest.mark.parametrize('version',[LEGACY,CORRECTED])
def test_runtime_prepares_same_features_as_versioned_dataset_path(monkeypatch,version):
    from entry_ai.raw_events import runtime as module
    from entry_ai.raw_events.workflow_data import regenerate_features_with_audit
    raw=sources(False)
    expected=regenerate_features_with_audit(raw,preprocessing_version=version,show_progress=False)[0]
    captured=[]
    monkeypatch.setattr(module,'read_market',lambda *a,**k:pd.DataFrame())
    monkeypatch.setattr(module,'finalize_snapshots',lambda frame,**kwargs:frame)
    def predict(frame,sessions,snapshots,models,**kwargs):
        captured.append(frame)
        return pd.DataFrame(columns=['timestamp']),None,None,None,None
    monkeypatch.setattr(module,'predict_frame',predict)
    runtime=runtime_instance(version)
    runtime.process_closed_candles(raw.to_dict('records'))
    pd.testing.assert_frame_equal(captured[0],expected)


def test_independent_audit_detects_admitted_mock_and_changed_exclusion_report():
    from entry_ai.raw_events.preprocessing_audit import verify_feature_sources
    from entry_ai.raw_events.workflow_data import regenerate_features_with_audit
    raw=sources()
    frame,sessions,*tail=regenerate_features_with_audit(raw,preprocessing_version=CORRECTED,show_progress=False)
    metadata={'preprocessing_version':CORRECTED,'preprocessing_report':tail[-1]}
    verify_feature_sources(raw,frame,sessions,metadata)
    changed=frame.copy();changed.loc[len(changed)-1,'pdh_atr']+=1
    with pytest.raises(AssertionError):verify_feature_sources(raw,changed,sessions,metadata)
    metadata['preprocessing_report']={**tail[-1],'confirmed_mock_rows':0}
    with pytest.raises(AssertionError,match='rejection accounting'):
        verify_feature_sources(raw,frame,sessions,metadata)
