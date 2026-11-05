"""Bounded database inputs stored compactly with each trained model.

Features are regenerated in memory. One compressed market snapshot preserves
independent verification; no persistent feature caches or external data folder.
"""
from dataclasses import asdict
from importlib.metadata import version
from pathlib import Path
import hashlib
import json
import joblib
import numpy as np
import pandas as pd
from sqlalchemy import text
from tqdm.auto import tqdm
from entry_ai.data.database import get_engine
from entry_ai.artifacts import ROOT,digest
from entry_ai.data.training_data_filter import filter_training_data
from entry_ai.features.feature_generator import build_causal_features
from entry_ai.features.classification import MODEL_INPUT_FEATURES
from entry_ai.evaluation.actionable import regular_session_mask
from entry_ai.session_utils import assign_session_id
from entry_ai.labeling.breakout import label_breakouts
from .common import atomic_json,read,check_hashes
from .config import LABEL
from .workflow_config import DATA_ROOT,START,CUTOFF,EVALUATION_END
from .options_context import QUERY,AGGREGATE_COLUMNS,finalize_snapshots,align_options_context
from .events import expansion_labels,cusum_events
from .preprocessing import LEGACY,CORRECTED,resolve_version,filter_feature_sources

VERSIONS=('numpy','pandas','xgboost','scikit-learn','joblib','tqdm')
CANDLE_QUERY="""SELECT * FROM raw_underlying_candles
 WHERE symbol='NIFTY' AND interval='ONE_MINUTE'
 AND timestamp>=:start AND timestamp<:cutoff ORDER BY timestamp,id"""

def stamp(value):
    value=pd.Timestamp(value)
    return value.tz_localize('Asia/Kolkata') if value.tzinfo is None else value.tz_convert('Asia/Kolkata')

def assert_window(times,start,stop):
    times=pd.DatetimeIndex(pd.to_datetime(times,utc=True))
    if times.hasnans or (len(times) and (times.min()<stamp(start) or times.max()>=stamp(stop))):
        raise ValueError('Market input escaped its declared exclusive date bounds')

def read_market(start,stop,query=CANDLE_QUERY,*,allow_empty=False):
    if not stamp(START)<=stamp(start)<stamp(stop)<=stamp(EVALUATION_END):raise ValueError('Invalid market query bounds')
    engine=get_engine()
    try:
        with engine.connect() as connection:
            with connection.begin():
                connection.execute(text('SET TRANSACTION READ ONLY'))
                connection.execute(text("SET LOCAL statement_timeout='300s'"))
                with tqdm(total=1,desc='Loading bounded market data',unit='query',leave=False) as bar:
                    frame=pd.read_sql(text(query),connection,params={
                        'start':stamp(start).to_pydatetime(),'cutoff':stamp(stop).to_pydatetime()})
                    bar.update()
    finally:engine.dispose()
    if frame.empty and not allow_empty:raise ValueError(f'No market data in [{start}, {stop})')
    assert_window(frame.timestamp,start,stop)
    return frame

def frame_fingerprint(frame):
    """Value/schema checksum independent of pickle blocks or file paths."""
    fingerprint=hashlib.sha256(json.dumps([(str(k),str(v)) for k,v in frame.dtypes.items()]).encode())
    fingerprint.update(pd.util.hash_pandas_object(frame,index=True).to_numpy().tobytes())
    return fingerprint.hexdigest()

def clean_candles(raw):
    clean,quality=filter_training_data(raw)
    values=clean[['open','high','low','close','volume']].to_numpy(float)
    invalid=~np.isfinite(values).all(axis=1)|(values[:,:4]<=0).any(axis=1)|(values[:,4]<0)
    rejected=clean.loc[invalid,['timestamp','open','high','low','close','volume']].copy()
    return clean.loc[~invalid].reset_index(drop=True),quality,rejected

def regenerate_features_with_audit(raw, *, preprocessing_version=LEGACY, show_progress=True):
    """Versioned feature path with explicit source-exclusion accounting."""
    clean,quality,rejected=clean_candles(raw)
    clean,preprocessing=filter_feature_sources(clean,preprocessing_version)
    sessions=assign_session_id(clean)
    if clean.empty:
        features=clean.copy()
        features['source_cache_position']=np.arange(0,dtype=int)
        return features,sessions,quality,rejected,preprocessing['off_minute_rows'],preprocessing
    features=build_causal_features(clean,sessions,show_progress=show_progress)
    times=pd.DatetimeIndex(pd.to_datetime(features.timestamp,utc=True))
    grid=times.as_unit('ns').asi8%60_000_000_000==0
    # Legacy position values intentionally precede post-feature grid filtering.
    features['source_cache_position']=np.arange(len(features))
    off_minute=int((~grid).sum()) if preprocessing_version==LEGACY else preprocessing['off_minute_rows']
    return (features.loc[grid].reset_index(drop=True),sessions.loc[grid].reset_index(drop=True),
            quality,rejected,off_minute,preprocessing)


def regenerate_features(raw, *, preprocessing_version=LEGACY, show_progress=True):
    """Keep the original five-result interface and legacy default for callers."""
    return regenerate_features_with_audit(raw,preprocessing_version=preprocessing_version,
                                         show_progress=show_progress)[:5]


def load_market_inputs(directory):
    directory=Path(directory).resolve()
    if not directory.is_relative_to(DATA_ROOT):raise ValueError('Inputs must belong to model artifacts')
    metadata=read(directory/'dataset.json')
    if metadata['storage']!='compact_model_inputs_v1':raise ValueError('Unsupported input storage')
    preprocessing_version=resolve_version(metadata)
    check_hashes(directory,metadata['files'])
    for name,expected in metadata['versions'].items():
        if version(name)!=expected:raise ValueError(f'Dataset dependency differs: {name}')
    packet=joblib.load(directory/'market.joblib')
    assert_window(packet['candles'].timestamp,metadata['query_parameters']['start_inclusive'],metadata['stop_exclusive'])
    assert_window(packet['options'].timestamp,metadata['query_parameters']['start_inclusive'],metadata['stop_exclusive'])
    raw,snapshots=packet['candles'],packet['options']
    if metadata['prefix_directory'] is not None:
        prefix=(ROOT/metadata['prefix_directory']).resolve()
        if prefix!=directory.parents[1]/'inputs':raise ValueError('Evaluation prefix escaped its model run')
        if digest(prefix/'dataset.json')!=metadata['prefix_dataset_sha256']:raise ValueError('Warmup snapshot changed')
        previous,previous_options,prefix_metadata=load_market_inputs(prefix)
        if resolve_version(prefix_metadata)!=preprocessing_version:
            raise ValueError('Evaluation preprocessing differs from frozen development inputs')
        raw=pd.concat([previous,raw],ignore_index=True)
        snapshots=pd.concat([previous_options[AGGREGATE_COLUMNS],snapshots[AGGREGATE_COLUMNS]],ignore_index=True)
    snapshots=finalize_snapshots(snapshots,cutoff=stamp(metadata['stop_exclusive']))
    if frame_fingerprint(snapshots)!=metadata['options_sha256']:raise ValueError('Option input values changed')
    if frame_fingerprint(raw)!=metadata['raw_sha256']:raise ValueError('Candle input values changed')
    return raw,snapshots,metadata

def load_dataset(directory):
    raw,_,metadata=load_market_inputs(directory)
    frame,sessions,_,_,_,preprocessing=regenerate_features_with_audit(
        raw,preprocessing_version=resolve_version(metadata))
    if 'preprocessing_report' in metadata and metadata['preprocessing_report']!=preprocessing:
        raise ValueError('Regenerated source-exclusion accounting differs from frozen inputs')
    if frame_fingerprint(frame)!=metadata['features_sha256'] or frame_fingerprint(sessions.to_frame())!=metadata['sessions_sha256']:
        raise ValueError('Regenerated features differ from frozen inputs')
    assert_window(frame.timestamp,metadata['start'],metadata['stop_exclusive'])
    return frame,sessions,metadata

def ensure_development_data(run_directory):
    """Never loads 2026, including when all previous artifacts were deleted."""
    return build_dataset(Path(run_directory)/'inputs',START,CUTOFF)

def build_dataset(directory,start,stop,*,prefix=None,preprocessing_version=None):
    directory=Path(directory).resolve()
    if not directory.is_relative_to(DATA_ROOT):raise ValueError('Inputs belong under artifacts/entry_ai')
    requested=None if preprocessing_version is None else resolve_version({'preprocessing_version':preprocessing_version})
    inherited=resolve_version(read(Path(prefix)/'dataset.json')) if prefix is not None else None
    if inherited is not None and requested is not None and requested!=inherited:
        raise ValueError('Evaluation preprocessing must inherit its frozen development version')
    if (directory/'dataset.json').exists():
        metadata=read(directory/'dataset.json');check_hashes(directory,metadata['files'])
        if (metadata['start'],metadata['stop_exclusive'])!=(start,stop):raise ValueError('Dataset boundaries changed')
        saved=resolve_version(metadata)
        expected=inherited if inherited is not None else requested
        if expected is not None and saved!=expected:raise ValueError('Dataset preprocessing version changed')
        return directory
    preprocessing_version=inherited if inherited is not None else requested or CORRECTED
    directory.mkdir(parents=True,exist_ok=True)
    query_start=CUTOFF if prefix is not None else start
    raw_new=read_market(query_start,stop)
    options_new=read_market(query_start,stop,QUERY)
    raw,aggregates=raw_new,options_new
    if prefix is not None:
        previous,previous_options,_=load_market_inputs(prefix)
        raw=pd.concat([previous,raw_new],ignore_index=True)
        aggregates=pd.concat([previous_options[AGGREGATE_COLUMNS],options_new],ignore_index=True)
    frame,sessions,quality,rejected,off_minute,preprocessing=regenerate_features_with_audit(
        raw,preprocessing_version=preprocessing_version)
    if frame.empty:raise ValueError('No admissible candle sources remain after preprocessing')
    snapshots=finalize_snapshots(aggregates,cutoff=stamp(stop))
    temp=directory/'market.joblib.tmp'
    joblib.dump({'candles':raw_new,'options':options_new},temp,compress=3)
    temp.replace(directory/'market.joblib')
    options=align_options_context(frame,snapshots,cutoff=stamp(stop))
    local=pd.to_datetime(frame.timestamp,utc=True).dt.tz_convert('Asia/Kolkata')
    regular=regular_session_mask(frame.timestamp)
    daily=frame.loc[regular].groupby(local[regular].dt.strftime('%Y-%m-%d')).size()
    coverage=pd.DataFrame({'year':local.dt.year,'regular':regular,
        'options_available':options.option_context_available,'finite_model_inputs':
        np.isfinite(frame[MODEL_INPUT_FEATURES].to_numpy(float)).all(axis=1)}).groupby('year').sum()
    metadata=dict(storage='compact_model_inputs_v1',status='complete',start=start,stop_exclusive=stop,
        preprocessing_version=preprocessing_version,preprocessing_report=preprocessing,
        first_timestamp=frame.timestamp.iloc[0],last_timestamp=frame.timestamp.iloc[-1],rows=len(frame),raw_rows=len(raw),
        cleaning=asdict(quality),additional_invalid_price_volume_rows=len(rejected),off_minute_rows=off_minute,
        rejected_price_volume_rows=rejected.to_dict('records'),versions={name:version(name) for name in VERSIONS},
        query_parameters={'start_inclusive':query_start,'stop_exclusive':stop},queries={'candles':CANDLE_QUERY,'options':QUERY},
        prefix_directory=str(Path(prefix).relative_to(ROOT)) if prefix is not None else None,
        prefix_dataset_sha256=digest(Path(prefix)/'dataset.json') if prefix is not None else None,
        regular_observed_sessions=len(daily),observed_sessions_with_fewer_than_375_bars=int((daily<375).sum()),
        year_coverage=coverage.reset_index().to_dict('records'),option_first=snapshots.timestamp.iloc[0],option_last=snapshots.timestamp.iloc[-1],
        features_sha256=frame_fingerprint(frame),sessions_sha256=frame_fingerprint(sessions.to_frame()),
        raw_sha256=frame_fingerprint(raw),options_sha256=frame_fingerprint(snapshots),files={'market.joblib':digest(directory/'market.joblib')})
    atomic_json(directory/'dataset.json',metadata)
    return directory

def causal_inputs(directory):
    frame,sessions,metadata=load_dataset(directory)
    _,snapshots,_=load_market_inputs(directory)
    options=align_options_context(frame,snapshots,cutoff=stamp(metadata['stop_exclusive']))
    regular=regular_session_mask(frame.timestamp)
    local=pd.to_datetime(frame.timestamp,utc=True).dt.tz_convert('Asia/Kolkata')
    minute=local.dt.hour.to_numpy()*60+local.dt.minute.to_numpy()
    available=(np.isfinite(frame[MODEL_INPUT_FEATURES].to_numpy(float)).all(axis=1)
        &options.option_context_available.to_numpy(bool)&regular&(minute>=570)&(minute<=899))
    raw,_=cusum_events(frame)
    return frame,sessions,options,regular,available,raw

def outcome_labels(frame,sessions,regular):
    labels=np.asarray(label_breakouts(frame,sessions,LABEL)['label'])
    right=np.minimum(np.arange(len(frame))+24,len(frame)-1)
    labels[~regular|~regular[right]]=-1
    return labels,expansion_labels(frame,sessions)

def development_periods(frame,regular):
    from .workflow_config import PROTOCOL
    times=pd.DatetimeIndex(pd.to_datetime(frame.timestamp,utc=True))
    assert_window(times,START,CUTOFF)
    bounds={name:(stamp(a),stamp(b)) for name,(a,b) in PROTOCOL['periods'].items()}
    parts={name:np.flatnonzero(regular&(times>=a)&(times<b)) for name,(a,b) in bounds.items()}
    for name in ('fit','cal'):
        p=parts[name];parts[name]=p[times[p]+pd.Timedelta(minutes=30)<bounds[name][1]]
        if not len(parts[name]):raise ValueError(f'No rows for {name}')
    return parts,bounds
