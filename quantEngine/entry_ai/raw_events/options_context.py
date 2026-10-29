"""Isolated, lagged option context from complete historical NIFTY snapshots.

No stored return/OI-change fields are consumed. Historical publication latency
is not available: the extra completed-bar lag is an explicit research assumption,
not proof that a live feed would have delivered every field at that instant.
"""
import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sqlalchemy import text
from tqdm.auto import tqdm

from entry_ai.data.database import get_engine
from entry_ai.artifacts import digest, save_json


OPTIONS_CONTEXT_VERSION = 'paired_options_previous_minute_v1'
OPTIONS_FEATURES = ['option_volume_imbalance', 'option_oi_imbalance',
                    'option_premium_body_difference']
START = pd.Timestamp('2020-01-01T00:00:00+05:30')
CUTOFF = pd.Timestamp('2026-01-01T00:00:00+05:30')
SUM_COLUMNS = ['call_volume', 'put_volume', 'call_oi', 'put_oi']
AGGREGATE_COLUMNS = ['timestamp', 'expiry_date', 'selected_rows', 'call_rows', 'put_rows',
                     'strike_count', 'paired_strikes', 'valid_rows', *SUM_COLUMNS,
                     'call_body_mean', 'put_body_mean']

# Aggregate in PostgreSQL before transfer: roughly 11 million source rows become
# about 500,000 snapshots. Actual expiry and strike define each contract pair.
QUERY = """
WITH pairs AS (
 SELECT timestamp, expiry_date, strike,
        count(*) AS pair_rows,
        count(*) FILTER (WHERE option_type='CALL') AS call_rows,
        count(*) FILTER (WHERE option_type='PUT') AS put_rows,
        count(*) FILTER (WHERE strike>0 AND strike<'Infinity'::float
            AND open>0 AND open<'Infinity'::float
            AND close>0 AND close<'Infinity'::float
            AND high>=greatest(open,close) AND high<'Infinity'::float
            AND low<=least(open,close) AND low>0
            AND volume>=0 AND open_interest>=0) AS valid_rows,
        sum(volume) FILTER (WHERE option_type='CALL') AS call_volume,
        sum(volume) FILTER (WHERE option_type='PUT') AS put_volume,
        sum(open_interest) FILTER (WHERE option_type='CALL') AS call_oi,
        sum(open_interest) FILTER (WHERE option_type='PUT') AS put_oi,
        avg((close-open)/nullif(open,0)) FILTER (WHERE option_type='CALL') AS call_body,
        avg((close-open)/nullif(open,0)) FILTER (WHERE option_type='PUT') AS put_body
 FROM raw_option_candles
 WHERE underlying='NIFTY' AND symbol='NIFTY' AND exchange='NSE_FNO'
   AND expiry_flag='WEEK' AND expiry_code=1 AND option_type IN ('CALL','PUT')
   AND timestamp>=:start AND timestamp<:cutoff
   AND is_muhurat IS NOT TRUE
 GROUP BY timestamp,expiry_date,strike
), snapshots AS (
 SELECT timestamp,expiry_date,sum(pair_rows) AS selected_rows,
        sum(call_rows) AS call_rows,sum(put_rows) AS put_rows,
        count(*) AS strike_count,
        count(*) FILTER(WHERE call_rows=1 AND put_rows=1 AND pair_rows=2) AS paired_strikes,
        sum(valid_rows) AS valid_rows,
        sum(call_volume) AS call_volume,sum(put_volume) AS put_volume,
        sum(call_oi) AS call_oi,sum(put_oi) AS put_oi,
        avg(call_body) AS call_body_mean,avg(put_body) AS put_body_mean
 FROM pairs GROUP BY timestamp,expiry_date
), ranked AS (
 SELECT *,row_number() OVER(PARTITION BY timestamp ORDER BY
     (expiry_date >= (timestamp AT TIME ZONE 'Asia/Kolkata')::date) DESC NULLS LAST,
     expiry_date ASC NULLS LAST) AS expiry_rank
 FROM snapshots
)
SELECT timestamp,expiry_date,selected_rows,call_rows,put_rows,strike_count,
       paired_strikes,valid_rows,call_volume,put_volume,call_oi,put_oi,
       call_body_mean,put_body_mean
FROM ranked WHERE expiry_rank=1 ORDER BY timestamp
"""


def _times(values, name):
    result = pd.DatetimeIndex(pd.to_datetime(values, utc=True))
    if result.hasnans or not result.is_unique or not result.is_monotonic_increasing:
        raise ValueError(f'{name} must be complete, unique and chronological')
    return result.as_unit('ns')


def finalize_snapshots(aggregates, *, cutoff=CUTOFF):
    """Validate the raw aggregate contract and leave invalid snapshots missing."""
    missing = set(AGGREGATE_COLUMNS) - set(aggregates)
    if missing:
        raise ValueError(f'Missing option aggregate columns: {sorted(missing)}')
    result = aggregates[AGGREGATE_COLUMNS].copy()
    times = _times(result.timestamp, 'Option snapshots')
    if len(times) and (times.min() < START or times.max() >= cutoff):
        raise ValueError('Option context extraction is restricted to 2020-2025')
    result['timestamp'] = times
    local = times.tz_convert('Asia/Kolkata')
    minute = local.hour*60 + local.minute
    expiry = pd.to_datetime(result.expiry_date, errors='coerce')
    date = pd.to_datetime(local.date)
    valid_expiry = expiry.notna().to_numpy() & (expiry.to_numpy() >= date.to_numpy())
    numeric = [name for name in AGGREGATE_COLUMNS if name not in ('timestamp','expiry_date')]
    values = result[numeric].apply(pd.to_numeric, errors='coerce').astype(float)
    result[numeric] = values
    valid = np.isfinite(values.to_numpy()).all(axis=1) & valid_expiry
    valid &= ((minute >= 9*60+15) & (minute < 15*60+30)
              & (local.second == 0) & (local.microsecond == 0) & (local.nanosecond == 0))
    for name, count in [('selected_rows',22),('call_rows',11),('put_rows',11),
                        ('strike_count',11),('paired_strikes',11),('valid_rows',22)]:
        valid &= result[name].to_numpy() == count
    valid &= (result[SUM_COLUMNS].to_numpy() >= 0).all(axis=1)
    volume = result.call_volume + result.put_volume
    oi = result.call_oi + result.put_oi
    valid &= (volume.to_numpy() > 0) & (oi.to_numpy() > 0)
    result[OPTIONS_FEATURES[0]] = (result.call_volume-result.put_volume)/volume.replace(0,np.nan)
    result[OPTIONS_FEATURES[1]] = (result.call_oi-result.put_oi)/oi.replace(0,np.nan)
    result[OPTIONS_FEATURES[2]] = result.call_body_mean-result.put_body_mean
    result.loc[~valid,OPTIONS_FEATURES] = np.nan
    result['valid_snapshot'] = valid
    result['expiry_date'] = expiry.dt.strftime('%Y-%m-%d')
    return result


def aggregate_option_rows(rows):
    """Small-frame reference for tests; production extraction uses QUERY."""
    required = ['timestamp','expiry_date','strike','option_type','open','high','low',
                'close','volume','open_interest']
    if any(name not in rows for name in required):
        raise ValueError('Raw option rows lack required contract/price fields')
    source = rows[required].copy()
    source['timestamp'] = pd.to_datetime(source.timestamp,utc=True)
    source['expiry_date'] = pd.to_datetime(source.expiry_date,errors='coerce')
    if not source.option_type.isin(['CALL','PUT']).all():
        raise ValueError('Expected only CALL and PUT rows')
    records = []
    for timestamp, current in source.groupby('timestamp',sort=True):
        trade_date = pd.Timestamp(timestamp).tz_convert('Asia/Kolkata').tz_localize(None).normalize()
        expiries = current.expiry_date.dropna().sort_values().unique()
        unexpired = expiries[expiries >= trade_date.to_datetime64()]
        expiry = unexpired[0] if len(unexpired) else expiries[0] if len(expiries) else pd.NaT
        chosen = current[current.expiry_date == expiry] if pd.notna(expiry) else current[current.expiry_date.isna()]
        numeric = chosen[['strike','open','high','low','close','volume','open_interest']].astype(float)
        valid = np.isfinite(numeric).all(axis=1) & (numeric.strike>0) & (numeric.open>0) & (numeric.close>0)
        valid &= ((numeric.high >= numeric[['open','close']].max(axis=1))
                  & (numeric.low <= numeric[['open','close']].min(axis=1)) & (numeric.low>0)
                  & (numeric.volume>=0) & (numeric.open_interest>=0))
        groups = chosen.groupby('strike',dropna=False)
        paired = sum(len(group)==2 and (group.option_type=='CALL').sum()==1 and
                     (group.option_type=='PUT').sum()==1 for _,group in groups)
        entry = dict(timestamp=timestamp,expiry_date=expiry,selected_rows=len(chosen),
                     call_rows=int((chosen.option_type=='CALL').sum()),
                     put_rows=int((chosen.option_type=='PUT').sum()),
                     strike_count=groups.ngroups,paired_strikes=paired,valid_rows=int(valid.sum()))
        for side,prefix in [('CALL','call'),('PUT','put')]:
            side_rows = chosen[chosen.option_type==side]
            entry[prefix+'_volume'] = side_rows.volume.sum()
            entry[prefix+'_oi'] = side_rows.open_interest.sum()
            entry[prefix+'_body_mean'] = ((side_rows.close-side_rows.open)/side_rows.open.replace(0,np.nan)).mean()
        records.append(entry)
    return finalize_snapshots(pd.DataFrame(records,columns=AGGREGATE_COLUMNS))


def align_options_context(frame_or_timestamps, snapshots, *, cutoff=CUTOFF):
    """Use the latest snapshot at least one full open-timestamp minute behind.

    Target candles are decided at target_open+1 minute. A source at target_open-1
    completed at target_open, leaving one complete minute of extra lag. Sources
    older than two open-timestamp minutes, from another IST date, or invalid fail
    closed. An invalid latest snapshot is not skipped to resurrect an older one.
    """
    series = frame_or_timestamps['timestamp'] if isinstance(frame_or_timestamps,pd.DataFrame) else frame_or_timestamps
    times = _times(series,'Target timestamps')
    index = series.index if isinstance(series,pd.Series) else pd.RangeIndex(len(times))
    if len(times) and times.max() >= cutoff:
        raise ValueError('Research option alignment must not consume 2026 or later targets')
    expected = finalize_snapshots(snapshots, cutoff=cutoff)
    for name in OPTIONS_FEATURES:
        if name in snapshots:
            np.testing.assert_allclose(expected[name],snapshots[name],rtol=1e-12,atol=1e-12,equal_nan=True)
    if 'valid_snapshot' in snapshots:
        np.testing.assert_array_equal(expected.valid_snapshot,snapshots.valid_snapshot)
    left = pd.DataFrame({'target_timestamp':times,'lookup_timestamp':times-pd.Timedelta(minutes=1)})
    right = expected[['timestamp','valid_snapshot',*OPTIONS_FEATURES]].rename(columns={'timestamp':'options_source_timestamp'})
    joined = pd.merge_asof(left,right,left_on='lookup_timestamp',right_on='options_source_timestamp',
                           direction='backward',tolerance=pd.Timedelta(minutes=1),allow_exact_matches=True)
    ages = (joined.target_timestamp-joined.options_source_timestamp).dt.total_seconds()/60
    target_day = joined.target_timestamp.dt.tz_convert('Asia/Kolkata').dt.date
    source_day = joined.options_source_timestamp.dt.tz_convert('Asia/Kolkata').dt.date
    local = joined.target_timestamp.dt.tz_convert('Asia/Kolkata')
    target_minute = local.dt.hour*60+local.dt.minute
    valid = (joined.valid_snapshot.eq(True) & ages.between(1,2) & (target_day==source_day)
             & target_minute.between(9*60+15,15*60+29)
             & (local.dt.second==0) & (local.dt.microsecond==0) & (local.dt.nanosecond==0))
    joined.loc[~valid,OPTIONS_FEATURES] = np.nan
    output = joined[OPTIONS_FEATURES].copy()
    output['option_context_available'] = valid.to_numpy()
    output['options_source_timestamp'] = joined.options_source_timestamp
    output['options_age_minutes'] = ages
    output.index = index
    return output


def _atomic_json(path,value):
    temporary = path.with_suffix(path.suffix+'.tmp')
    save_json(temporary,value)
    temporary.replace(path)


def load_context(directory):
    directory = Path(directory)
    metadata = json.loads((directory/'options_context.json').read_text(encoding='utf-8'))
    cache = directory/'options_context.joblib'
    if (metadata['status']!='complete' or metadata['version']!=OPTIONS_CONTEXT_VERSION
            or metadata['cache_sha256']!=digest(cache)
            or metadata['source_sha256']!=digest(Path(__file__))
            or metadata['query_sha256']!=hashlib.sha256(QUERY.encode()).hexdigest()):
        raise ValueError('Option context cache/source changed or extraction incomplete')
    snapshots = joblib.load(cache)
    checked = finalize_snapshots(snapshots)
    pd.testing.assert_frame_equal(checked,snapshots)
    return snapshots,metadata


def extract_context(directory):
    """Execute one fixed read-only pre-2026 aggregate and seal a reusable cache."""
    directory = Path(directory)
    if (directory/'options_context.json').exists():
        return load_context(directory)
    directory.mkdir(parents=True,exist_ok=True)
    engine = get_engine()
    try:
        with engine.connect() as connection:
            transaction = connection.begin()
            connection.execute(text('SET TRANSACTION READ ONLY'))
            connection.execute(text("SET LOCAL statement_timeout='180s'"))
            with tqdm(total=1,desc='Extracting lagged option snapshots',unit='query',leave=False) as progress:
                raw = pd.read_sql(text(QUERY),connection,params={'start':START.to_pydatetime(),'cutoff':CUTOFF.to_pydatetime()})
                progress.update()
            transaction.rollback()
    finally:
        engine.dispose()
    snapshots = finalize_snapshots(raw)
    if snapshots.empty:
        raise ValueError('No pre-2026 option snapshots available')
    counts = snapshots.groupby(snapshots.timestamp.dt.tz_convert('Asia/Kolkata').dt.year).agg(
        snapshots=('valid_snapshot','size'),valid_snapshots=('valid_snapshot','sum'))
    cache = directory/'options_context.joblib'
    temporary = cache.with_suffix('.joblib.tmp')
    joblib.dump(snapshots,temporary,compress=3)
    temporary.replace(cache)
    query_path = directory/'options_context_query.sql'
    if not query_path.exists():
        query_path.write_text(QUERY,encoding='utf-8')
    elif query_path.read_text(encoding='utf-8') != QUERY:
        raise ValueError('Existing option query differs; use a new output directory')
    metadata = {'status':'complete','version':OPTIONS_CONTEXT_VERSION,
        'created_at_utc':datetime.now(timezone.utc).isoformat(),'features':OPTIONS_FEATURES,
        'source_sha256':digest(Path(__file__)),'query_sha256':hashlib.sha256(QUERY.encode()).hexdigest(),
        'cache_sha256':digest(cache),'aggregate_hash':hashlib.sha256(pd.util.hash_pandas_object(snapshots,index=True).values.tobytes()).hexdigest(),
        'rows':len(snapshots),'valid_snapshots':int(snapshots.valid_snapshot.sum()),
        'selected_source_rows':int(snapshots.selected_rows.sum()),
        'first_timestamp':snapshots.timestamp.iloc[0],'last_timestamp':snapshots.timestamp.iloc[-1],
        'year_counts':counts.reset_index(names='year').to_dict('records'),
        'query_parameters':{'start_inclusive':START,'stop_exclusive':CUTOFF},
        'contract':'NIFTY WEEK/code1; earliest nonexpired actual expiry per timestamp; exactly 11 paired actual strikes, one CALL and PUT per strike; valid positive OHLC and nonnegative volume/OI.',
        'timing':'Target decision at open+1min; source open <= target open-1min, at most 2min old and same IST date; no overnight fill. Invalid latest snapshot fails closed.',
        'formulas':{OPTIONS_FEATURES[0]:'(CALL volume sum - PUT volume sum) / total volume',
                    OPTIONS_FEATURES[1]:'(CALL OI sum - PUT OI sum) / total OI',
                    OPTIONS_FEATURES[2]:'mean CALL (close-open)/open - mean PUT (close-open)/open'},
        'limitations':['Instrument token is the underlying security ID; expiry_date and strike establish pairing.',
                       'Historical API publication latency and revisions cannot be verified from stored records; extra one-bar lag is an explicit assumption.',
                       'No option-derived target or stored change_in_oi/spot_return is used; no inference of profitability.',
                       'Missing/invalid snapshots remain missing; compare candidates on matched coverage.'],
        'source_audit':{'endpoint':'Dhan /charts/rollingoption','option_activity_source':'raw volume/open_interest from broker arrays',
            'jan2023_spot_alignment_audit':{'matched_rows':173228,'exact_primary_close_matches':173228},
            'pre2026_underlying_1530_open_rows':529,'pre2026_underlying_outside_regular_open_rows':63445,
            'underlying_volume_warning':'Zero throughout 2023/2024; positive underlying volume appears abruptly in November 2025. Do not treat index volume as validated futures volume.'}}
    _atomic_json(directory/'options_context.json',metadata)
    return snapshots,metadata


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('study_directory',type=Path)
    arguments=parser.parse_args()
    print('Option-context extraction started.',flush=True)
    _, metadata=extract_context(arguments.study_directory)
    print(f'Option-context extraction complete: {metadata["rows"]} snapshots saved.',flush=True)
