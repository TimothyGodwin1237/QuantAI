"""Extend the completed candle audit without fitting or modifying its outputs."""
from pathlib import Path
import gc
import json

import joblib
import numpy as np
import pandas as pd
from tqdm.auto import tqdm

from .audit import ROOT, OUT, BASE, sha, grid_mask, as_records
from entry_ai.raw_events.workflow_data import clean_candles
from entry_ai.features.feature_generator import build_causal_features
from entry_ai.features.classification import MODEL_INPUT_FEATURES
from entry_ai.features.setup_relative import build_setup_relative
from entry_ai.session_utils import assign_session_id
from entry_ai.evaluation.actionable import regular_session_mask
from entry_ai.raw_events.options_context import align_options_context, finalize_snapshots
from entry_ai.raw_events.events import cusum_events
from entry_ai.raw_events.core import representation


def main():
    output=OUT/'result2.json'
    if output.exists():raise FileExistsError('Preserve the completed result2.json; do not overwrite')
    print('Extended pre-2026 candle audit started...')
    first=json.loads((OUT/'result.json').read_text())
    days=sorted(first['off_minute_days'])
    # Reuse actual frozen causal features, native mask and exact fitted positions.
    cache=ROOT/'research/directional_recovery_20261029/development.joblib'
    saved=joblib.load(cache)
    old_frame, _, _, _, _, old_context, old_relative, old_columns, old_native=saved
    local=pd.to_datetime(old_frame.timestamp,utc=True).dt.tz_convert('Asia/Kolkata')
    old_days=local.dt.strftime('%Y-%m-%d')
    positions=np.load(BASE/'training_positions.npz')
    fit=np.zeros(len(old_frame),bool);fit[positions['fit']]=True
    fit2=np.zeros(len(old_frame),bool);fit2[positions['fit2']]=True
    relevant=old_days.isin(days)|old_days.eq('2022-04-11')
    original=old_frame.loc[relevant].copy()
    original['_saved_native']=old_native[relevant]
    original['_saved_fit']=fit[relevant];original['_saved_fit2']=fit2[relevant]
    original['_saved_side']=old_context.price_action_side.to_numpy()[relevant]
    apr11=old_context.loc[old_days.eq('2022-04-11')].copy()
    apr11['_saved_native']=old_native[old_days.eq('2022-04-11')]
    apr11['_saved_fit']=fit[old_days.eq('2022-04-11')]
    apr11['_saved_fit2']=fit2[old_days.eq('2022-04-11')]
    del saved,old_frame,old_context,old_relative,old_columns,old_native,local,old_days,fit,fit2,relevant
    gc.collect()
    packet=joblib.load(BASE/'inputs/market.joblib');raw=packet['candles']
    assert pd.to_datetime(raw.timestamp,utc=True).max()<pd.Timestamp('2026-01-01',tz='Asia/Kolkata')
    clean,_,_=clean_candles(raw)
    aligned=clean.loc[grid_mask(clean)].copy()
    off=clean.loc[~grid_mask(clean)].copy();off['floor']=pd.DatetimeIndex(off.timestamp).floor('min')
    pair=off['floor'].isin(aligned.timestamp)
    paired=aligned.set_index('timestamp').loc[off.loc[pair,'floor']]
    pair_equal=np.isclose(off.loc[pair,['open','high','low','close']].to_numpy(),
        paired[['open','high','low','close']].to_numpy(),rtol=0,atol=1e-8).all(axis=1)
    # Generate one exact prefix from 2020, so there is no short-window warmup or
    # gap-offset discrepancy. Only change is rejecting off-minute rows BEFORE
    # feature calculation; neither calendar nor volume semantics is changed.
    stop=pd.Timestamp(max(days),tz='Asia/Kolkata')+pd.Timedelta(days=1)
    prefix=aligned.loc[aligned.timestamp<stop].reset_index(drop=True)
    corrected=build_causal_features(prefix,assign_session_id(prefix),show_progress=True)
    corrected=corrected.loc[pd.to_datetime(corrected.timestamp,utc=True).dt.tz_convert('Asia/Kolkata').dt.strftime('%Y-%m-%d').isin(days)].reset_index(drop=True)
    snapshots=finalize_snapshots(packet['options'].loc[packet['options'].timestamp<stop],cutoff=stop)
    options=align_options_context(corrected,snapshots,cutoff=stop)
    clocks=pd.to_datetime(corrected.timestamp,utc=True).dt.tz_convert('Asia/Kolkata')
    minute=clocks.dt.hour*60+clocks.dt.minute
    finite=np.isfinite(corrected[MODEL_INPUT_FEATURES].to_numpy(float)).all(axis=1)
    available=finite&options.option_context_available.to_numpy(bool)&regular_session_mask(corrected.timestamp)&minute.between(570,899)
    trigger,_=cusum_events(corrected)
    _,relative,columns,native=representation(corrected,options,available,trigger,'raw_cusum')
    original=original.set_index('timestamp').loc[corrected.timestamp]
    assert list(original.index)==list(corrected.timestamp)
    old_finite=np.isfinite(original[MODEL_INPUT_FEATURES].to_numpy(float)).all(axis=1)
    changed=(~np.isclose(original[MODEL_INPUT_FEATURES].to_numpy(float),corrected[MODEL_INPUT_FEATURES].to_numpy(float),
        rtol=1e-9,atol=1e-12,equal_nan=True)).any(axis=1)
    day_stats=[]
    day_array=clocks.dt.strftime('%Y-%m-%d').to_numpy()
    for day in tqdm(days,desc='Accounting affected sessions',unit='day'):
        use=day_array==day
        old_n=original['_saved_native'].to_numpy(bool)
        day_stats.append(dict(day=day,off_minute_rows=first['off_minute_days'][day],on_minute_rows=int(use.sum()),
            old_finite_inputs=int((use&old_finite).sum()),new_finite_inputs=int((use&finite).sum()),
            old_native_candidates=int((use&old_n).sum()),new_native_candidates=int((use&native).sum()),
            changed_saved_fit_rows=int((use&changed&original['_saved_fit'].to_numpy(bool)).sum()),
            changed_saved_stage2_fit_rows=int((use&changed&original['_saved_fit2'].to_numpy(bool)).sum())))
    # Isolate anchor contamination using unchanged ATR/CUSUM/model inputs.
    # This is not a fully recomputed no-mock pipeline nor a prediction claim.
    corrected_anchor=apr11.copy();atr=apr11.atr_pct*apr11.close
    corrected_anchor['pdh_atr']=(apr11.close-17842.4)/atr
    corrected_anchor['pdl_atr']=(apr11.close-17602.2)/atr
    before_relative=build_setup_relative(apr11);after_relative=build_setup_relative(corrected_anchor)
    names=['previous_day_ahead_clearance_atr','previous_day_behind_distance_atr']
    anchor_changed=(~np.isclose(before_relative[names],after_relative[names],equal_nan=True,rtol=1e-9,atol=1e-12)).any(axis=1)
    samples=[]
    for pos in np.flatnonzero(anchor_changed&apr11['_saved_fit2'].to_numpy(bool))[:5]:
        samples.append(dict(timestamp=apr11.timestamp.iloc[pos].isoformat(),saved_stage2_fit=True,
            before={n:float(before_relative[n].iloc[pos]) for n in names},
            without_mock_anchor={n:float(after_relative[n].iloc[pos]) for n in names}))
    rt=pd.to_datetime(raw.timestamp,utc=True).dt.tz_convert('Asia/Kolkata')
    v=raw.loc[rt.dt.year.eq(2025)].copy();vt=rt.loc[v.index]
    vday=vt.dt.strftime('%Y-%m-%d');nonzero=v.volume.ne(0)
    daily=v.groupby(vday).agg(rows=('volume','size'),nonzero=('volume',lambda a:int(a.ne(0).sum())),
        min_volume=('volume','min'),max_volume=('volume','max'),sum_volume=('volume','sum'))
    positive_day=daily.loc[daily.nonzero>0]
    volume_quantiles=v.loc[nonzero,'volume'].quantile([0,.01,.1,.5,.9,.99,1]).to_dict()
    result=dict(scope='Frozen <=2025 snapshot and existing cache; no fitting, 2026 or outcome selection',
        input_hashes={'market.joblib':sha(BASE/'inputs/market.joblib'),'result.json':sha(OUT/'result.json'),
            'development.joblib':sha(cache),'audit2.py':sha(__file__)},
        malformed_timestamp_pairs=dict(off_minute_rows=len(off),same_minute_aligned_partner=int(pair.sum()),
            absent_aligned_partner=int((~pair).sum()),same_ohlc_partner=int(pair_equal.sum())),
        exact_prefix_start=prefix.timestamp.iloc[0].isoformat(),exact_prefix_stop_exclusive=stop.isoformat(),
        malformed_day_accounting=day_stats,
        malformed_day_totals={name:sum(d[name] for d in day_stats) for name in day_stats[0] if name!='day'},
        confirmed_mock_anchor_impact=dict(day='2022-04-11',rows=len(apr11),native_candidates=int(apr11['_saved_native'].sum()),
            saved_fit_rows=int(apr11['_saved_fit'].sum()),saved_stage2_fit_rows=int(apr11['_saved_fit2'].sum()),
            changed_native_anchor_rows=int((anchor_changed&apr11['_saved_native'].to_numpy(bool)).sum()),
            changed_saved_stage2_anchor_rows=int((anchor_changed&apr11['_saved_fit2'].to_numpy(bool)).sum()),
            samples=samples,scope='Anchor-only counterfactual; full feature/session recomputation impact not estimated'),
        volume_2025=dict(rows=len(v),nonzero_rows=int(nonzero.sum()),positive_dates=len(positive_day),
            first_nonzero_timestamp=v.loc[nonzero,'timestamp'].iloc[0].isoformat(),
            last_nonzero_timestamp=v.loc[nonzero,'timestamp'].iloc[-1].isoformat(),
            nonzero_quantiles=volume_quantiles,positive_dates_summary=as_records(positive_day.reset_index()),
            first_nonzero_samples=as_records(v.loc[nonzero].head(6)),last_nonzero_samples=as_records(v.loc[nonzero].tail(4)),
            source_limit='Current collector directly stores vendor response volume, but stored rows lack original response/provider provenance/version. Nonzero volume is a distribution shift, not proof of corruption.'))
    output.write_text(json.dumps(result,indent=2,default=str,allow_nan=True),encoding='utf-8')
    print(f'Extended candle audit complete. Saved {output}.')


if __name__=='__main__':main()
