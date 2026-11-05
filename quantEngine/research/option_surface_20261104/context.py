"""Causal IV-only surface research; no target access or production imports changed."""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sqlalchemy import text

from entry_ai.data.database import get_engine
from .availability_audit import FILTER

SURFACE_FEATURES = ['surface_atm_iv_spread','surface_otm_iv_skew','surface_skew_change_5m']
LEVEL_FEATURES = SURFACE_FEATURES[:2]
START = pd.Timestamp('2020-01-01T00:00:00+05:30')
CUTOFF = pd.Timestamp('2026-01-01T00:00:00+05:30')
IV_CEILING = 300.0
VERSION = 'paired_iv_surface_20261104_v1'
QUERY = f"""
WITH pairs AS (
 SELECT timestamp,expiry_date,strike,count(*) AS pair_rows,
 count(*) FILTER(WHERE option_type='CALL') AS call_rows,
 count(*) FILTER(WHERE option_type='PUT') AS put_rows,
 count(*) FILTER(WHERE strike>0 AND strike<'Infinity'::float
 AND open>0 AND open<'Infinity'::float AND close>0 AND close<'Infinity'::float
 AND high>=greatest(open,close) AND high<'Infinity'::float
 AND low<=least(open,close) AND low>0 AND volume>=0 AND open_interest>=0) AS valid_rows,
 min(underlying_close) AS spot_min,max(underlying_close) AS spot_max,
 avg(underlying_close) AS spot,
 max(implied_volatility) FILTER(WHERE option_type='CALL') AS call_iv,
 max(implied_volatility) FILTER(WHERE option_type='PUT') AS put_iv,
 sum(volume) AS volume,sum(open_interest) AS oi
 FROM raw_option_candles WHERE {FILTER} GROUP BY timestamp,expiry_date,strike
), ranked_pairs AS (
 SELECT *,row_number() OVER(PARTITION BY timestamp,expiry_date ORDER BY abs(strike-spot),strike) AS atm_rank
 FROM pairs
), snapshots AS (
 SELECT timestamp,expiry_date,sum(pair_rows) AS selected_rows,sum(call_rows) AS call_rows,
 sum(put_rows) AS put_rows,count(*) AS strike_count,
 count(*) FILTER(WHERE pair_rows=2 AND call_rows=1 AND put_rows=1) AS paired_strikes,
 sum(valid_rows) AS valid_rows,min(spot_min) AS spot_min,max(spot_max) AS spot_max,
 sum(volume) AS volume,sum(oi) AS oi,
 string_agg(strike::text,',' ORDER BY strike) AS strike_grid,
 max(strike)-min(strike)=500 AND bool_and(mod(strike,50)=0) AS regular_grid,
 max(strike) FILTER(WHERE atm_rank=1) AS atm_strike,
 max(call_iv) FILTER(WHERE atm_rank=1) AS atm_call_iv,
 max(put_iv) FILTER(WHERE atm_rank=1) AS atm_put_iv,
 count(*) FILTER(WHERE strike>spot AND strike<=spot+150) AS otm_call_count,
 count(*) FILTER(WHERE strike<spot AND strike>=spot-150) AS otm_put_count,
 count(*) FILTER(WHERE strike>spot AND strike<=spot+150 AND call_iv>0 AND call_iv<={IV_CEILING}) AS otm_call_valid,
 count(*) FILTER(WHERE strike<spot AND strike>=spot-150 AND put_iv>0 AND put_iv<={IV_CEILING}) AS otm_put_valid,
 avg(call_iv) FILTER(WHERE strike>spot AND strike<=spot+150) AS otm_call_iv,
 avg(put_iv) FILTER(WHERE strike<spot AND strike>=spot-150) AS otm_put_iv
 FROM ranked_pairs GROUP BY timestamp,expiry_date
), ranked AS (
 SELECT *,row_number() OVER(PARTITION BY timestamp ORDER BY
 (expiry_date>=(timestamp AT TIME ZONE 'Asia/Kolkata')::date) DESC NULLS LAST,
 expiry_date ASC NULLS LAST) AS expiry_rank FROM snapshots
)
SELECT * FROM ranked WHERE expiry_rank=1 ORDER BY timestamp
"""

def _times(values):
    times = pd.DatetimeIndex(pd.to_datetime(values,utc=True)).as_unit('ns')
    if times.hasnans or not times.is_unique or not times.is_monotonic_increasing:
        raise ValueError('Timestamps must be unique, chronological and complete')
    if len(times) and (times.min()<START or times.max()>=CUTOFF):
        raise ValueError('Option surface study restricted to 2020-2025')
    return times

def finalize_snapshots(aggregates):
    """Validate levels, then exact-five-minute changes within unchanged contracts."""
    out=aggregates.copy().reset_index(drop=True)
    times=_times(out.timestamp)
    out['timestamp']=times
    local=times.tz_convert('Asia/Kolkata')
    expiry=pd.to_datetime(out.expiry_date,errors='coerce')
    out['expiry_date']=expiry.dt.strftime('%Y-%m-%d')
    numeric=['selected_rows','call_rows','put_rows','strike_count','paired_strikes','valid_rows',
             'spot_min','spot_max','volume','oi','atm_strike','atm_call_iv','atm_put_iv',
             'otm_call_count','otm_put_count','otm_call_valid','otm_put_valid','otm_call_iv','otm_put_iv']
    out[numeric]=out[numeric].apply(pd.to_numeric,errors='coerce').astype(float)
    valid=np.isfinite(out[numeric].to_numpy()).all(axis=1)
    for name,count in [('selected_rows',22),('call_rows',11),('put_rows',11),('strike_count',11),
                       ('paired_strikes',11),('valid_rows',22),('otm_call_count',3),('otm_put_count',3),
                       ('otm_call_valid',3),('otm_put_valid',3)]:
        valid &= out[name].to_numpy()==count
    valid &= out.regular_grid.fillna(False).to_numpy(dtype=bool)
    valid &= out.strike_grid.notna().to_numpy()
    valid &= ((out.spot_min>0)&(out.spot_max-out.spot_min<=0.05)&(out.volume>0)&(out.oi>0)).to_numpy()
    valid &= ((out.atm_call_iv>0)&(out.atm_call_iv<=IV_CEILING)&(out.atm_put_iv>0)&(out.atm_put_iv<=IV_CEILING)).to_numpy()
    valid &= expiry.notna().to_numpy() & (expiry.to_numpy()>=pd.to_datetime(local.date).to_numpy())
    minute=local.hour*60+local.minute
    valid &= (minute>=555)&(minute<930)&(local.second==0)&(local.microsecond==0)&(local.nanosecond==0)
    out[SURFACE_FEATURES[0]]=(out.atm_call_iv-out.atm_put_iv)/(out.atm_call_iv+out.atm_put_iv)
    out[SURFACE_FEATURES[1]]=(out.otm_call_iv-out.otm_put_iv)/(out.otm_call_iv+out.otm_put_iv)
    out.loc[~valid,SURFACE_FEATURES[:2]]=np.nan
    out['valid_level']=valid
    previous=out[['timestamp','expiry_date','strike_grid','atm_strike',SURFACE_FEATURES[1],'valid_level']].copy()
    previous['timestamp']=previous.timestamp+pd.Timedelta(minutes=5)
    previous=previous.rename(columns={c:'previous_'+c for c in previous if c!='timestamp'})
    joined=out.merge(previous,on='timestamp',how='left',validate='one_to_one',sort=False)
    prior_time=times-pd.Timedelta(minutes=5)
    same_day=prior_time.tz_convert('Asia/Kolkata').date==local.date
    delta_valid=valid & same_day & joined.previous_valid_level.eq(True).to_numpy()
    for field in ['expiry_date','strike_grid','atm_strike']:
        delta_valid &= joined[field].eq(joined['previous_'+field]).to_numpy()
    out[SURFACE_FEATURES[2]]=out[SURFACE_FEATURES[1]]-joined['previous_'+SURFACE_FEATURES[1]]
    out.loc[~delta_valid,SURFACE_FEATURES[2]]=np.nan
    out['valid_snapshot']=delta_valid
    return out

def align_surface_context(frame,snapshots,lag_minutes=1,*,include_change=True):
    """Extra completed-bar lag; invalid latest rows are never skipped."""
    if lag_minutes not in (1,3):
        raise ValueError('Predeclared lag must be 1 or 3 minutes')
    series=frame.timestamp if isinstance(frame,pd.DataFrame) else frame
    times=_times(series)
    source=finalize_snapshots(snapshots)
    left=pd.DataFrame({'timestamp':times,'lookup':times-pd.Timedelta(minutes=lag_minutes)})
    validity='valid_snapshot' if include_change else 'valid_level'
    right=source[['timestamp',validity,*SURFACE_FEATURES]].rename(columns={'timestamp':'options_source_timestamp',validity:'valid_source'})
    out=pd.merge_asof(left,right,left_on='lookup',right_on='options_source_timestamp',direction='backward',
                      tolerance=pd.Timedelta(minutes=1),allow_exact_matches=True)
    same_day=out.timestamp.dt.tz_convert('Asia/Kolkata').dt.date.eq(out.options_source_timestamp.dt.tz_convert('Asia/Kolkata').dt.date)
    local=times.tz_convert('Asia/Kolkata')
    minute=local.hour*60+local.minute
    target_clock=(minute>=555)&(minute<930)&(local.second==0)&(local.microsecond==0)&(local.nanosecond==0)
    valid=out.valid_source.eq(True)&same_day&target_clock
    out.loc[~valid,SURFACE_FEATURES]=np.nan
    out['option_surface_available']=valid
    out=out.drop(columns=['lookup','valid_source'])
    out.index=frame.index if isinstance(frame,(pd.DataFrame,pd.Series)) else pd.RangeIndex(len(times))
    return out

def extract_context(directory):
    """Create/reuse one immutable compact extract; no 2026 rows or outcomes."""
    directory=Path(directory)
    directory.mkdir(parents=True,exist_ok=True)
    path=directory/'surface_snapshots.joblib'
    metadata_path=directory/'surface_snapshots.json'
    query_hash=hashlib.sha256(QUERY.encode()).hexdigest()
    if path.exists() or metadata_path.exists():
        if not(path.exists() and metadata_path.exists()):
            raise ValueError('Incomplete context checkpoint; inspect before restarting extraction')
        meta=json.loads(metadata_path.read_text(encoding='utf-8'))
        if (meta['version']!=VERSION or meta['features']!=SURFACE_FEATURES or meta['iv_ceiling_percent']!=IV_CEILING
            or meta['query_sha256']!=query_hash or meta['cache_sha256']!=hashlib.sha256(path.read_bytes()).hexdigest()):
            raise ValueError('Context checkpoint hash mismatch')
        cached=joblib.load(path)
        rebuilt=finalize_snapshots(cached)
        for name in ['valid_level','valid_snapshot']:
            np.testing.assert_array_equal(cached[name],rebuilt[name])
        np.testing.assert_allclose(cached[SURFACE_FEATURES],rebuilt[SURFACE_FEATURES],rtol=1e-12,atol=1e-12,equal_nan=True)
        return rebuilt,meta
    engine=get_engine()
    try:
        with engine.connect() as connection:
            connection.execute(text('SET TRANSACTION READ ONLY'))
            connection.execute(text("SET LOCAL statement_timeout='15min'"))
            aggregates=pd.read_sql_query(text(QUERY),connection)
    finally:
        engine.dispose()
    snapshots=finalize_snapshots(aggregates)
    temporary=path.with_suffix('.partial')
    joblib.dump(snapshots,temporary,compress=3)
    temporary.replace(path)
    meta={'version':VERSION,'created_utc':datetime.now(timezone.utc).isoformat(),'query':QUERY,
          'query_sha256':query_hash,'cache_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
          'rows':len(snapshots),'valid_levels':int(snapshots.valid_level.sum()),'valid_snapshots':int(snapshots.valid_snapshot.sum()),
          'first_timestamp':str(snapshots.timestamp.min()),'last_timestamp':str(snapshots.timestamp.max()),
          'features':SURFACE_FEATURES,'iv_ceiling_percent':IV_CEILING,'source_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
          'formulas':{'atm':'(call_iv-put_iv)/(call_iv+put_iv) at nearest strike; tie lower strike',
                      'otm':'(mean_3_otm_call_iv-mean_3_otm_put_iv)/(sum of those means)',
                      'change':'otm skew minus exact five minutes earlier only unchanged expiry, ATM strike and all11strikegrid'},
          'limitation':'Historical publication latency unobserved; reconstructed calendar expiry; IV source methodology not independently verified.'}
    metadata_path.write_text(json.dumps(meta,indent=2)+'\n',encoding='utf-8')
    return snapshots,meta
