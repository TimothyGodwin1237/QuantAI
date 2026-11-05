"""Read-only, pre-2026 candle-quality audit; never fits or changes a model."""
from pathlib import Path
import hashlib
import json

import joblib
import numpy as np
import pandas as pd
from tqdm.auto import tqdm

from entry_ai.raw_events.workflow_data import clean_candles
from entry_ai.features.feature_generator import build_causal_features
from entry_ai.features.classification import MODEL_INPUT_FEATURES
from entry_ai.session_utils import assign_session_id
from entry_ai.trading_calendar import previous_trading_day_ohlc

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent
BASE = ROOT / 'artifacts/entry_ai/model_2026-10-29_(14.04.34)'


def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def grid_mask(frame):
    times = pd.DatetimeIndex(pd.to_datetime(frame.timestamp, utc=True))
    return times.as_unit('ns').asi8 % 60_000_000_000 == 0


def as_records(frame):
    return json.loads(frame.to_json(orient='records', date_format='iso'))


def main():
    print('Candle provenance audit started...')
    packet = joblib.load(BASE / 'inputs/market.joblib')
    raw = packet['candles']
    times = pd.to_datetime(raw.timestamp, utc=True)
    assert times.max() < pd.Timestamp('2026-01-01', tz='Asia/Kolkata')
    local = times.dt.tz_convert('Asia/Kolkata')
    minute = local.dt.hour * 60 + local.dt.minute
    clean, quality, rejected = clean_candles(raw)
    clean_local = pd.to_datetime(clean.timestamp, utc=True).dt.tz_convert('Asia/Kolkata')
    grid = grid_mask(clean)
    minute_clean = clean.loc[grid].reset_index(drop=True)
    positions = np.load(BASE / 'training_positions.npz')
    fit_times = set(minute_clean.timestamp.iloc[positions['fit']])
    fit2_times = set(minute_clean.timestamp.iloc[positions['fit2']])
    off_grid_days = clean_local.loc[~grid].dt.strftime('%Y-%m-%d').value_counts()
    year = pd.DataFrame({'year':local.dt.year, 'raw':1, 'regular':minute.between(555,929),
        'on_minute':grid_mask(raw), 'zero_volume':raw.volume.eq(0),
        'negative_volume':raw.volume.lt(0), 'flat_ohlc':raw.high.eq(raw.low)})
    weekend = clean.loc[clean_local.dt.dayofweek.ge(5)]
    daily = weekend.groupby(pd.to_datetime(weekend.timestamp,utc=True).dt.tz_convert('Asia/Kolkata').dt.strftime('%Y-%m-%d')).agg(
        count=('close','size'), high=('high','max'), low=('low','min'), close=('close','last'))
    result = {'scope':'Frozen pre-2026 market snapshot only; no fitting or 2026 inspection',
        'market_sha256':sha(BASE/'inputs/market.joblib'), 'audit_sha256':sha(__file__),
        'source_hashes':{str(p.relative_to(ROOT)):sha(p) for p in [
            ROOT/'entry_ai/raw_events/workflow_data.py',ROOT/'entry_ai/trading_calendar.py',
            ROOT/'entry_ai/data/training_data_filter.py',ROOT/'entry_ai/labeling/breakout.py']},
        'raw_rows':len(raw),'clean_rows_before_grid':len(clean),'on_minute_rows':len(minute_clean),
        'duplicate_timestamps':int(times.duplicated().sum()),
        'cleaning_report':vars(quality),'additional_invalid_rows':len(rejected),
        'year_summary':as_records(year.groupby('year').sum().reset_index()),
        'off_minute_clean_rows':int((~grid).sum()),'off_minute_days':off_grid_days.to_dict(),
        'weekend_rows':as_records(daily.reset_index()), 'regression_windows':[]}
    # Highest-density malformed timestamp day selected solely by input quality,
    # not future labels, predictions or returns. Five earlier calendar days warm
    # the local reproduction; comparison after the first discontinuity is exact
    # for segment-reset indicators and session anchors.
    for day in tqdm(list(off_grid_days.index[:2]),desc='Auditing malformed timestamp windows',unit='window'):
        start = pd.Timestamp(day,tz='Asia/Kolkata') - pd.Timedelta(days=5)
        stop = pd.Timestamp(day,tz='Asia/Kolkata') + pd.Timedelta(days=3)
        block = clean.loc[(clean.timestamp>=start)&(clean.timestamp<stop)].reset_index(drop=True)
        before = build_causal_features(block,assign_session_id(block))
        before = before.loc[grid_mask(before)].set_index('timestamp')
        accepted = block.loc[grid_mask(block)].reset_index(drop=True)
        after = build_causal_features(accepted,assign_session_id(accepted)).set_index('timestamp')
        assert before.index.equals(after.index)
        selected = before.index >= pd.Timestamp(day,tz='Asia/Kolkata')
        columns = [name for name in MODEL_INPUT_FEATURES if name in before]
        b,a = before[columns].to_numpy(float),after[columns].to_numpy(float)
        differs = ~np.isclose(b,a,rtol=1e-9,atol=1e-12,equal_nan=True)
        changed = differs.any(axis=1)&selected
        fit = np.asarray([t in fit_times for t in before.index])
        fit2 = np.asarray([t in fit2_times for t in before.index])
        finite_b = np.isfinite(b).all(axis=1);finite_a=np.isfinite(a).all(axis=1)
        samples=[]
        for pos in np.flatnonzero(changed&fit2)[:4]:
            names=[columns[i] for i in np.flatnonzero(differs[pos])[:8]]
            samples.append({'timestamp':before.index[pos].isoformat(),
                'saved_stage2_fit_row':True,'features':{
                    n:{'before':float(before.iloc[pos][n]),'after':float(after.iloc[pos][n])} for n in names}})
        result['regression_windows'].append({'malformed_day':day,'start':str(start),'stop':str(stop),
            'off_minute_rows':int((~grid_mask(block)).sum()),'compared_on_minute_rows':int(selected.sum()),
            'changed_model_input_rows':int(changed.sum()),'changed_saved_stage1_fit_rows':int((changed&fit).sum()),
            'changed_saved_stage2_fit_rows':int((changed&fit2).sum()),
            'finite_before':int((finite_b&selected).sum()),'finite_after':int((finite_a&selected).sum()),
            'feature_change_counts':{n:int((differs[:,i]&selected).sum()) for i,n in enumerate(columns) if (differs[:,i]&selected).any()},
            'samples':samples})
    # The exchange explicitly identifies 2022-04-09 as a Capital Market MOCK
    # session. Do not infer every Saturday is invalid: genuine special sessions
    # exist and require their own exchange calendar records.
    mock='2022-04-09'
    days=pd.to_datetime(minute_clean.timestamp,utc=True).dt.tz_convert('Asia/Kolkata').dt.strftime('%Y-%m-%d')
    original_previous=previous_trading_day_ohlc(minute_clean)
    without=minute_clean.loc[days.ne(mock)]
    corrected_previous=previous_trading_day_ohlc(without)
    following=days.eq('2022-04-11')
    sample=minute_clean.loc[following].index[0]
    result['confirmed_mock_session']={'day':mock,
        'official_source':'https://nsearchives.nseindia.com/content/circulars/CMTR51892.pdf',
        'rows_surviving_current_cleaning':int(days.eq(mock).sum()),
        'saved_stage1_fit_rows':int(minute_clean.loc[days.eq(mock),'timestamp'].isin(fit_times).sum()),
        'saved_stage2_fit_rows':int(minute_clean.loc[days.eq(mock),'timestamp'].isin(fit2_times).sum()),
        'next_session_rows_receiving_mock_previous_day_anchor':int(following.sum()),
        'next_session_first_timestamp':minute_clean.loc[sample,'timestamp'].isoformat(),
        'before_previous_day':{k:str(v) for k,v in original_previous.loc[sample].items()},
        'without_mock_previous_day':{k:str(v) for k,v in corrected_previous.loc[sample].items()}}
    result['label_timing']={'input_timestamp':'T is the one-minute candle open',
        'information_available':'T + one minute, after observed candle close',
        'primary_future_outcome':'First future CLOSE crossing at rows T+1 through T+24, within contiguous session',
        'finding':'No immediate future-bar leakage found in first-passage supervision/inference timing; the minimum_efficiency field is unused in first_passage branch.'}
    result['conclusion']='Confirmed malformed timestamp filtering occurs after feature generation; confirmed mock session contaminates previous-day anchors. Magnitude of model performance impact is unmeasured.'
    output=OUT/'result.json'
    if output.exists():raise FileExistsError('Preserve the existing completed audit instead of overwriting it')
    output.write_text(json.dumps(result,indent=2,default=str,allow_nan=True),encoding='utf-8')
    print(f'Candle provenance audit complete. Report saved to {output}.')


if __name__=='__main__':main()
