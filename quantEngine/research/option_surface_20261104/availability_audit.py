"""Read-only, outcome-free audit of pre-2026 option surface availability."""
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import json

from sqlalchemy import text
from entry_ai.data.database import get_engine

ROOT = Path(__file__).resolve().parents[3]
OUTPUT = Path(__file__).with_name('availability.json')
FILTER = """
underlying='NIFTY' AND symbol='NIFTY' AND exchange='NSE_FNO'
AND expiry_flag='WEEK' AND expiry_code=1 AND option_type IN ('CALL','PUT')
AND timestamp >= TIMESTAMPTZ '2020-01-01 00:00:00+05:30'
AND timestamp < TIMESTAMPTZ '2026-01-01 00:00:00+05:30'
AND is_muhurat IS NOT TRUE
"""
YEAR_QUERY = f"""
SELECT date_part('year',timestamp AT TIME ZONE 'Asia/Kolkata')::int AS year,
count(*) AS rows,count(DISTINCT timestamp) AS timestamps,
min(timestamp) AS first_timestamp,max(timestamp) AS last_timestamp,
count(*) FILTER(WHERE implied_volatility>0 AND implied_volatility<'Infinity'::float) AS positive_finite_iv,
count(*) FILTER(WHERE underlying_close>0 AND underlying_close<'Infinity'::float) AS positive_finite_spot,
min(implied_volatility) AS iv_min,max(implied_volatility) AS iv_max,
avg(implied_volatility) AS iv_mean,
count(*) FILTER(WHERE implied_volatility>300) AS iv_above_300,
count(*) FILTER(WHERE implied_volatility>1000) AS iv_above_1000
FROM raw_option_candles WHERE {FILTER} GROUP BY 1 ORDER BY 1
"""
SNAPSHOT_QUERY = f"""
WITH pairs AS (
 SELECT timestamp,expiry_date,strike,count(*) AS rows,
 count(*) FILTER(WHERE option_type='CALL') AS calls,
 count(*) FILTER(WHERE option_type='PUT') AS puts,
 count(*) FILTER(WHERE strike>0 AND strike<'Infinity'::float
 AND open>0 AND open<'Infinity'::float AND close>0 AND close<'Infinity'::float
 AND high>=greatest(open,close) AND high<'Infinity'::float
 AND low<=least(open,close) AND low>0 AND volume>=0 AND open_interest>=0) AS valid_ohlc,
 min(underlying_close) AS min_spot,max(underlying_close) AS max_spot,
 avg(underlying_close) AS spot,
 max(implied_volatility) FILTER(WHERE option_type='CALL') AS call_iv,
 max(implied_volatility) FILTER(WHERE option_type='PUT') AS put_iv,
 sum(volume) AS volume,sum(open_interest) AS oi
 FROM raw_option_candles WHERE {FILTER} GROUP BY timestamp,expiry_date,strike
), ranked_pairs AS (
 SELECT *,row_number() OVER(PARTITION BY timestamp,expiry_date ORDER BY abs(strike-spot),strike) AS atm_rank
 FROM pairs
), snapshots AS (
 SELECT timestamp,expiry_date,sum(rows) AS rows,sum(calls) AS calls,sum(puts) AS puts,
 count(*) AS strikes,count(*) FILTER(WHERE rows=2 AND calls=1 AND puts=1) AS pairs,
 sum(valid_ohlc) AS valid_ohlc,min(min_spot) AS min_spot,max(max_spot) AS max_spot,
 sum(volume) AS volume,sum(oi) AS oi,
 bool_and(call_iv>0 AND call_iv<'Infinity'::float AND put_iv>0 AND put_iv<'Infinity'::float) AS all_positive_iv,
 bool_and(call_iv>0 AND call_iv<=300 AND put_iv>0 AND put_iv<=300) AS all_bounded_iv,
 count(*) FILTER(WHERE atm_rank=1 AND call_iv>0 AND call_iv<=300 AND put_iv>0 AND put_iv<=300) AS atm_bounded_iv,
 count(*) FILTER(WHERE strike>spot AND strike<=spot+150 AND call_iv>0 AND call_iv<=300) AS otm_call_bounded_iv,
 count(*) FILTER(WHERE strike<spot AND strike>=spot-150 AND put_iv>0 AND put_iv<=300) AS otm_put_bounded_iv
 FROM ranked_pairs GROUP BY timestamp,expiry_date
), ranked_snapshots AS (
 SELECT *,row_number() OVER(PARTITION BY timestamp ORDER BY
 (expiry_date>=(timestamp AT TIME ZONE 'Asia/Kolkata')::date) DESC NULLS LAST,
 expiry_date ASC NULLS LAST) AS expiry_rank,
 count(*) OVER(PARTITION BY timestamp) AS expiry_count
 FROM snapshots
), flags AS (
 SELECT *,rows=22 AND calls=11 AND puts=11 AND strikes=11 AND pairs=11 AND valid_ohlc=22
 AND volume>0 AND oi>0 AND expiry_date>=(timestamp AT TIME ZONE 'Asia/Kolkata')::date
 AND (timestamp AT TIME ZONE 'Asia/Kolkata')::time>='09:15'::time
 AND (timestamp AT TIME ZONE 'Asia/Kolkata')::time<'15:30'::time AS base_valid
 FROM ranked_snapshots WHERE expiry_rank=1
)
SELECT date_part('year',timestamp AT TIME ZONE 'Asia/Kolkata')::int AS year,
count(*) AS snapshots,count(*) FILTER(WHERE base_valid) AS base_valid_snapshots,
count(*) FILTER(WHERE expiry_count>1) AS multiple_expiry_snapshots,
count(*) FILTER(WHERE base_valid AND max_spot=min_spot) AS base_exact_spot_coherence,
count(*) FILTER(WHERE base_valid AND max_spot-min_spot<=0.05) AS base_spot_spread_at_most_005,
max(max_spot-min_spot) AS maximum_spot_spread,
count(*) FILTER(WHERE base_valid AND all_positive_iv) AS base_all_positive_iv,
count(*) FILTER(WHERE base_valid AND all_bounded_iv) AS base_all_iv_in_0_300,
count(*) FILTER(WHERE base_valid AND atm_bounded_iv=1) AS base_atm_iv_in_0_300,
count(*) FILTER(WHERE base_valid AND max_spot-min_spot<=0.05 AND atm_bounded_iv=1
 AND otm_call_bounded_iv>=3 AND otm_put_bounded_iv>=3) AS base_atm_and_three_otm_each_iv_0_300,
count(*) FILTER(WHERE base_valid AND max_spot-min_spot<=0.05 AND atm_bounded_iv=1
 AND otm_call_bounded_iv>=3 AND otm_put_bounded_iv>=3
 AND expiry_date>(timestamp AT TIME ZONE 'Asia/Kolkata')::date) AS same_surface_nonexpiry_only
FROM flags GROUP BY 1 ORDER BY 1
"""

def main():
    if OUTPUT.exists():
        raise FileExistsError(f'Preserving existing audit: {OUTPUT}')
    print('Option surface availability audit started.')
    engine = get_engine()
    with engine.connect() as connection:
        connection.execute(text('SET TRANSACTION READ ONLY'))
        connection.execute(text("SET LOCAL statement_timeout='10min'"))
        years = [dict(row) for row in connection.execute(text(YEAR_QUERY)).mappings()]
        snapshots = [dict(row) for row in connection.execute(text(SNAPSHOT_QUERY)).mappings()]
    engine.dispose()
    source_paths = [Path(__file__), ROOT/'datasetCollectorAPI/src/collectors/optionHistorical.collector.js',
                    ROOT/'datasetCollectorAPI/src/utils/expiryUtils.js',
                    ROOT/'quantEngine/entry_ai/raw_events/options_context.py']
    report = {
        'status':'completed', 'created_utc':datetime.now(timezone.utc).isoformat(),
        'client_date':'2026-11-04', 'read_only':True,
        'bounds':{'start_inclusive':'2020-01-01T00:00:00+05:30','end_exclusive':'2026-01-01T00:00:00+05:30'},
        'queried_outcome_labels':False,'year_row_coverage':years,'snapshot_coverage':snapshots,
        'queries':{'year':YEAR_QUERY,'snapshot':SNAPSHOT_QUERY},
        'source_hashes':{str(path.relative_to(ROOT)):sha256(path.read_bytes()).hexdigest() for path in source_paths},
        'cautions':[
            '300 percent IV ceiling is an availability sensitivity screen, not a tuned signal threshold; no outcomes queried.',
            'Collector overwrites API expiry_date using its static calendar. Contract identity is reconstructed, not an independently preserved broker identifier.',
            'created_at/updated_at are ingestion/backfill timestamps, not historical publication or exchange receipt time.',
            'Minute IV is available in broker historical response; contemporaneous availability remains unverified. Require completed-bar lag and sensitivity checks.',
            'Missing IV is stored as zero; do not treat it as a real zero volatility estimate.',
            'Stored spot/premium/OI return deltas can cross actual expiry identity; only raw levels plus explicit causal identity-aware differences are eligible.'
        ]}
    OUTPUT.write_text(json.dumps(report,indent=2,default=str)+'\n',encoding='utf-8')
    print(f'Option surface availability audit complete. Report saved: {OUTPUT}')

if __name__=='__main__':
    main()
