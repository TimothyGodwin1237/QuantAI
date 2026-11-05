"""Reproducibility and portability without a sibling data/config/db package."""
import ast
import os
import shutil
import subprocess
import sys
from pathlib import Path
import numpy as np
import pandas as pd
import pytest
from entry_ai.artifacts import ROOT
from entry_ai.raw_events import workflow_data as storage
from entry_ai.raw_events.options_context import aggregate_option_rows,AGGREGATE_COLUMNS
from tests.test_actionable_options import option_rows
from test_trading_calendar import market_candles

def test_compact_market_roundtrip_regenerates_exact_features_and_detects_tampering(monkeypatch,tmp_path):
    raw=market_candles(['2024-01-02','2024-01-03'])
    snapshots=aggregate_option_rows(option_rows('2024-01-02T04:00Z','2024-01-04'))[AGGREGATE_COLUMNS]
    calls=[]
    def fetch(start,stop,query=storage.CANDLE_QUERY,**kwargs):
        calls.append((start,stop))
        return (snapshots if query==storage.QUERY else raw).copy()
    monkeypatch.setattr(storage,'DATA_ROOT',tmp_path)
    monkeypatch.setattr(storage,'read_market',fetch)
    directory=storage.build_dataset(tmp_path/'model'/'inputs','2020-01-01','2026-01-01')
    expected,sessions,*_=storage.regenerate_features(raw)
    actual,actual_sessions,metadata=storage.load_dataset(directory)
    pd.testing.assert_frame_equal(expected,actual,check_exact=True)
    pd.testing.assert_series_equal(sessions,actual_sessions,check_exact=True)
    assert {p.name for p in directory.iterdir()}=={'dataset.json','market.joblib'}
    assert calls==[('2020-01-01','2026-01-01')]*2
    assert metadata['features_sha256']==storage.frame_fingerprint(expected)
    with (directory/'market.joblib').open('ab') as stream:stream.write(b'altered')
    with pytest.raises(ValueError,match='Changed artifact'):storage.load_dataset(directory)

def test_feature_checksum_covers_values_schema_and_order():
    a=pd.DataFrame({'a':[1.,2.],'b':[3.,4.]})
    assert storage.frame_fingerprint(a)==storage.frame_fingerprint(a.copy())
    changed=a.copy();changed.loc[0,'a']=9.
    assert storage.frame_fingerprint(a)!=storage.frame_fingerprint(changed)
    assert storage.frame_fingerprint(a)!=storage.frame_fingerprint(a[['b','a']])

def test_no_eligible_candidates_abstains_without_calling_an_empty_model():
    from entry_ai.raw_events.core import scores
    class NoEmptyPredictions:
        def predict_proba(self,frame):
            raise AssertionError('A skipped model must not execute')
    frame=pd.DataFrame({'price_action_side':[2,2]})
    native=np.zeros(2,bool);positions=np.arange(2)
    calibration={stage:{'method':'identity'} for stage in ('stage1','stage2')}
    move,call,raw_move,raw_call=scores(frame,frame,[],native,frame,positions,
        NoEmptyPredictions(),NoEmptyPredictions(),{'calibration':calibration})
    np.testing.assert_array_equal(move,[0.,0.])
    np.testing.assert_array_equal(call,[.5,.5])
    np.testing.assert_array_equal(raw_move,move)
    np.testing.assert_array_equal(raw_call,call)

def test_entry_ai_training_cli_and_runtime_work_without_research_or_sibling_packages(tmp_path):
    shutil.copytree(ROOT/'entry_ai',tmp_path/'entry_ai',ignore=shutil.ignore_patterns('__pycache__'))
    env=dict(os.environ);env.pop('PYTHONPATH',None)
    result=subprocess.run([sys.executable,'-B','-c',
        'import entry_ai.raw_events.workflow; import entry_ai.raw_events.runtime; import entry_ai.raw_events.replay; '
        'import entry_ai.raw_events.streaming_runtime; '
        'import sys,runpy; assert "db.connection" not in sys.modules; assert "config.settings" not in sys.modules; '
        'assert not any(n == "research" or n.startswith("research.") for n in sys.modules); '
        'sys.argv=["entry_ai.train","--help"]; runpy.run_module("entry_ai.train",run_name="__main__")'],
        cwd=tmp_path,env=env,capture_output=True,text=True)
    assert result.returncode==0,result.stderr
    assert 'Train the fixed raw-event continuation architecture' in result.stdout
    assert not (tmp_path/'data').exists()
    assert not (tmp_path/'research').exists()
    assert not (tmp_path/'artifacts').exists()

def test_model_code_has_no_legacy_input_paths_or_sibling_imports():
    for path in (ROOT/'entry_ai').rglob('*.py'):
        source=path.read_text(encoding='utf-8-sig')
        assert 'artifacts/raw_event_inputs' not in source,str(path)
        assert "ROOT / 'data/entry_ai'" not in source,str(path)
        for node in ast.walk(ast.parse(source)):
            if isinstance(node,ast.ImportFrom) and node.level==0:
                assert (node.module or '').split('.')[0] not in {'research','db','config'},str(path)
            if isinstance(node,ast.Import):
                assert all(alias.name.split('.')[0] not in {'research','db','config'} for alias in node.names),str(path)


def test_active_test_suite_has_no_imports_from_deleted_research_package():
    for path in (ROOT/'tests').rglob('*.py'):
        for node in ast.walk(ast.parse(path.read_text(encoding='utf-8-sig'))):
            if isinstance(node,ast.ImportFrom) and node.level==0:
                assert (node.module or '').split('.')[0]!='research',str(path)
            if isinstance(node,ast.Import):
                assert all(alias.name.split('.')[0]!='research' for alias in node.names),str(path)
