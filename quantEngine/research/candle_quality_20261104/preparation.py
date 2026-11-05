"""Versioned, isolated correction of source eligibility before causal features.

This does not alter production or the saved model. Only malformed minute bars
and one exchange-confirmed mock session are removed from the frozen snapshot.
"""
from dataclasses import asdict
from importlib.metadata import version
from pathlib import Path
import gc
import json

import joblib
import numpy as np
import pandas as pd

from .audit import ROOT,OUT,BASE,sha,grid_mask
from entry_ai.raw_events.workflow_data import clean_candles, outcome_labels
from entry_ai.raw_events.options_context import finalize_snapshots, align_options_context
from entry_ai.features.feature_generator import build_causal_features
from entry_ai.features.classification import MODEL_INPUT_FEATURES
from entry_ai.raw_events.events import cusum_events
from entry_ai.raw_events.core import representation
from entry_ai.raw_events.config import LABEL
from entry_ai.session_utils import assign_session_id
from entry_ai.evaluation.actionable import regular_session_mask

VERSION='minute_grid_before_features_and_confirmed_mock_exclusion_v1'
CUTOFF=pd.Timestamp('2026-01-01',tz='Asia/Kolkata')
CONFIRMED_MOCK_SESSIONS={
    '2022-04-09':'https://nsearchives.nseindia.com/content/circulars/CMTR51892.pdf',
}


def clean_quality_candles(raw):
    """Reject inadmissible sources before indicators; never round/fill candles."""
    times=pd.DatetimeIndex(pd.to_datetime(raw.timestamp,utc=True))
    if times.hasnans or (len(times) and times.max()>=CUTOFF):
        raise ValueError('Corrected research inputs must be valid and strictly pre-2026')
    clean,quality,rejected=clean_candles(raw)
    aligned=grid_mask(clean)
    local=pd.to_datetime(clean.timestamp,utc=True).dt.tz_convert('Asia/Kolkata')
    mock=local.dt.strftime('%Y-%m-%d').isin(CONFIRMED_MOCK_SESSIONS).to_numpy()
    report=dict(version=VERSION,existing_cleaning=asdict(quality),
        invalid_price_volume_rows=len(rejected),off_minute_rows=int((~aligned).sum()),
        confirmed_mock_rows=int(mock.sum()),combined_exclusions=int((~aligned|mock).sum()),
        mock_sessions=CONFIRMED_MOCK_SESSIONS)
    return clean.loc[aligned&~mock].reset_index(drop=True),report


def prepare_market_features(raw,*,show_progress=False):
    clean,report=clean_quality_candles(raw)
    sessions=assign_session_id(clean)
    frame=build_causal_features(clean,sessions,show_progress=show_progress)
    frame['source_cache_position']=np.arange(len(frame))
    return frame,sessions,report


def protocol():
    return dict(version=VERSION,cutoff_exclusive=CUTOFF.isoformat(),primary_label=asdict(LABEL),
        changes=['Exclude off-minute rows before feature generation instead of afterward',
            'Exclude only exchange-confirmed 2022-04-09 Capital Market mock session before features'],
        unchanged=['Original 2020–2025 snapshot; no DB extraction','Classifiers, calibration, policy and gates',
            'Primary label geometry and fixed 30-minute supervised purge','All other Saturdays and volume values',
            'Regular-hours convention including existing 15:30 source handling'],
        limitations=['Other suspicious Saturday sessions are not classified without official evidence',
            'Corrected ATR can change training labels under the unchanged target definition',
            'No prediction improvement is asserted by data-quality correction alone'])


def _sources():
    old=json.loads((BASE/'inputs.json').read_text())['source_hashes']
    for name,expected in old.items():
        if sha(ROOT/name)!=expected:raise ValueError(f'Pinned production source changed: {name}')
    return {**old,str(Path(__file__).relative_to(ROOT)):sha(__file__),
        str(Path(__file__).with_name('audit.py').relative_to(ROOT)):sha(Path(__file__).with_name('audit.py'))}


def load_corrected():
    cache=OUT/'corrected.joblib';metadata=OUT/'corrected.json'
    sources=_sources();spec=protocol();market=BASE/'inputs/market.joblib'
    if metadata.exists():
        saved=json.loads(metadata.read_text())
        if saved['status']!='complete' or saved['sources']!=sources or saved['protocol']!=spec:
            raise ValueError('Corrected cache provenance changed')
        if saved['market_sha256']!=sha(market) or saved['cache_sha256']!=sha(cache):
            raise ValueError('Corrected cache or original snapshot changed')
        return joblib.load(cache)
    if cache.exists():raise ValueError('Unverified partial corrected cache exists; inspect before resuming')
    original_cache=ROOT/'research/directional_recovery_20261029/development.joblib'
    old=joblib.load(original_cache)
    old_minimal=pd.DataFrame(dict(timestamp=old[0].timestamp,atr_pct=old[0].atr_pct,
        label=old[3],large=old[4],native=old[8]))
    del old;gc.collect()
    packet=joblib.load(market)
    frame,sessions,report=prepare_market_features(packet['candles'],show_progress=True)
    snapshots=finalize_snapshots(packet['options'],cutoff=CUTOFF)
    options=align_options_context(frame,snapshots,cutoff=CUTOFF)
    local=pd.to_datetime(frame.timestamp,utc=True).dt.tz_convert('Asia/Kolkata')
    minute=local.dt.hour.to_numpy()*60+local.dt.minute.to_numpy()
    regular=regular_session_mask(frame.timestamp)
    available=(np.isfinite(frame[MODEL_INPUT_FEATURES].to_numpy(float)).all(axis=1)
        &options.option_context_available.to_numpy(bool)&regular&(minute>=570)&(minute<=899))
    trigger,_=cusum_events(frame)
    labels,large=outcome_labels(frame,sessions,regular)
    context,relative,columns,native=representation(frame,options,available,trigger,'raw_cusum')
    data=(frame,sessions,regular,labels,large,context,relative,columns,native)
    matched=old_minimal.set_index('timestamp').loc[frame.timestamp]
    old_labels=matched.label.to_numpy(int)
    valid=(old_labels>=0)&(labels>=0)
    old_native=matched.native.to_numpy(bool)
    by_year=[]
    for year in sorted(local.dt.year.unique()):
        use=local.dt.year.to_numpy()==year
        old_year=pd.to_datetime(old_minimal.timestamp,utc=True).dt.tz_convert('Asia/Kolkata').dt.year.to_numpy()==year
        by_year.append(dict(year=int(year),old_rows=int(old_year.sum()),new_rows=int(use.sum()),
            old_native=int((old_minimal.native.to_numpy(bool)&old_year).sum()),new_native=int((native&use).sum()),
            matched_valid_label_rows=int((valid&use).sum()),
            matched_label_changes=int((valid&use&(old_labels!=labels)).sum()),
            matched_common_native_label_changes=int((valid&use&old_native&native&(old_labels!=labels)).sum()),
            original_valid_now_invalid=int((use&(old_labels>=0)&(labels<0)).sum()),
            original_invalid_now_valid=int((use&(old_labels<0)&(labels>=0)).sum())))
    changed_label=np.flatnonzero(valid&(old_labels!=labels))
    examples=[dict(timestamp=frame.timestamp.iloc[i].isoformat(),original_label=int(old_labels[i]),
        corrected_label=int(labels[i]),original_atr_pct=float(matched.atr_pct.iloc[i]),
        corrected_atr_pct=float(frame.atr_pct.iloc[i])) for i in changed_label[:20]]
    temp=OUT/'corrected.joblib.tmp';joblib.dump(data,temp,compress=3);temp.replace(cache)
    meta=dict(status='complete',protocol=spec,sources=sources,
        market_sha256=sha(market),original_cache_sha256=sha(original_cache),cache_sha256=sha(cache),
        versions={name:version(name) for name in ['numpy','pandas','xgboost','scikit-learn','joblib','tqdm']},
        cleaning=report,year_accounting=by_year,label_change_examples=examples,
        first_timestamp=frame.timestamp.iloc[0].isoformat(),last_timestamp=frame.timestamp.iloc[-1].isoformat(),
        rows=len(frame),native_rows=int(native.sum()),primary_label_definition_unchanged=True,
        test_2026_accessed=False)
    metadata.write_text(json.dumps(meta,indent=2),encoding='utf-8')
    return data


if __name__=='__main__':
    print('Preparing corrected pre-2026 causal inputs...')
    load_corrected()
    print('Corrected input preparation complete. Cache and provenance saved.')
