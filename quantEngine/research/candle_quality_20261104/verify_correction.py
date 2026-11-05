"""Independent input-selection, chronological fitting and saved-model audit."""
from datetime import datetime, timezone
from pathlib import Path
import json

import joblib
import numpy as np
import pandas as pd
import xgboost as xgb
from tqdm.auto import tqdm

from entry_ai.artifacts import ROOT, digest
from entry_ai.features.feature_generator import build_causal_features
from entry_ai.features.classification import MOVE_FEATURES, MODEL_INPUT_FEATURES
from entry_ai.session_utils import assign_session_id
from entry_ai.labeling.breakout import BreakoutConfig
from entry_ai.verify_classification_run import independent_labels
from entry_ai.raw_events.common import read, check_hashes, atomic_json
from entry_ai.raw_events.independent import (
    independent_clock, independent_cusum, independent_expansion, independent_options_context,
    raw_context, independent_calibration, subset_check,
)
from research.directional_recovery_20261029 import audit as prior

STUDY=Path(__file__).resolve().parent
OUTPUT=STUDY/'comparison'
BASE=prior.BASELINE
YEARS=(2023,2024,2025)


def evidence():
    paths=[Path(__file__),STUDY/'preparation.py',STUDY/'run_correction.py',STUDY/'corrected.json',
           STUDY/'corrected.joblib',STUDY/'audit.py',BASE/'inputs/market.joblib',
           OUTPUT/'protocol.json',OUTPUT/'study_complete.json',OUTPUT/'experiments.csv']
    meta=read(STUDY/'corrected.json');check_hashes(ROOT,meta['sources'])
    paths += [ROOT/name for name in meta['sources']]
    check_hashes(BASE,read(prior.STUDY/'provenance.json')['baseline_hashes'])
    paths += [BASE/name for name in read(prior.STUDY/'provenance.json')['baseline_hashes']]
    for year in YEARS:
        directory=OUTPUT/f'fold_{year}';done=read(directory/'complete.json')
        prior.require(done['status']=='complete','Incomplete correction experiment')
        check_hashes(directory,done['hashes'])
        paths += [directory/'complete.json',*[directory/name for name in done['hashes']]]
        original=prior.STUDY/f'fold_{year}'/'baseline'
        check_hashes(original,read(original/'complete.json')['hashes'])
        paths += [original/'complete.json',original/'predictions.csv']
    return {str(p.relative_to(ROOT)):digest(p) for p in sorted(set(paths))}


def input_data():
    meta=read(STUDY/'corrected.json')
    prior.require(meta['status']=='complete' and not meta['test_2026_accessed'],'Invalid preparation status')
    prior.require(meta['cache_sha256']==digest(STUDY/'corrected.joblib'),'Cache changed')
    packet=joblib.load(BASE/'inputs/market.joblib');raw=packet['candles']
    times=pd.DatetimeIndex(pd.to_datetime(raw.timestamp,utc=True)).as_unit('ns')
    prior.require(times.is_unique and times.is_monotonic_increasing,'Raw snapshot duplicates/order changed')
    prior.require(times.min()>=pd.Timestamp('2020-01-01',tz='Asia/Kolkata') and
                  times.max()<pd.Timestamp('2026-01-01',tz='Asia/Kolkata'),'Input escaped development bounds')
    local=times.tz_convert('Asia/Kolkata');minutes=local.hour*60+local.minute
    values=raw[['open','high','low','close','volume']].to_numpy(float)
    valid=np.isfinite(values).all(axis=1)&(values[:,:4]>0).all(axis=1)&(values[:,4]>=0)
    valid &= (values[:,1]>=np.maximum(values[:,0],values[:,3])) & (values[:,2]<=np.minimum(values[:,0],values[:,3]))
    valid &= (minutes>=555)&(minutes<=930)&(times.asi8%60_000_000_000==0)
    valid &= ~raw.is_muhurat.eq(True).to_numpy()
    valid &= local.strftime('%Y-%m-%d')!='2022-04-09'
    clean=raw.loc[valid].reset_index(drop=True)
    sessions=assign_session_id(clean)
    frame=build_causal_features(clean,sessions,show_progress=True)
    frame['source_cache_position']=np.arange(len(frame))
    cache=joblib.load(STUDY/'corrected.joblib')
    pd.testing.assert_frame_equal(frame,cache[0]);pd.testing.assert_series_equal(sessions,cache[1])
    times,_,dates,minute=independent_clock(frame.timestamp)
    regular=(minute>=555)&(minute<930)
    labels=independent_labels(frame,sessions,np.arange(len(frame)),BreakoutConfig(**meta['protocol']['primary_label']))
    right=np.minimum(np.arange(len(frame))+24,len(frame)-1);labels[~regular|~regular[right]]=-1
    large=independent_expansion(frame,np.asarray(sessions))
    options=independent_options_context(times,packet['options'])
    available=np.isfinite(frame[MODEL_INPUT_FEATURES].to_numpy(float)).all(axis=1)&options.option_context_available.to_numpy(bool)&(minute>=570)&(minute<=899)
    raw_event,_=independent_cusum(frame)
    context,relative,native,population=raw_context(frame,options,available,raw_event)
    for saved,actual in ((cache[2],regular),(cache[3],labels),(cache[4],large),(cache[8],native)):
        np.testing.assert_array_equal(saved,actual)
    pd.testing.assert_frame_equal(cache[6],relative)
    prior.require(cache[7]==list(relative),'Feature contract changed')
    del cache
    return frame,np.asarray(sessions),times,dates,regular,labels,large,raw_event,context,relative,native,population


def models_and_periods(data,year):
    frame,_,times,_,regular,labels,large,_,context,relative,native,_=data
    directory=OUTPUT/f'fold_{year}';info=read(directory/'fit.json')
    stamp=lambda s:pd.Timestamp(s,tz='Asia/Kolkata')
    bounds={'fit':(stamp('2020-08-03'),stamp(f'{year-1}-01-01')),
            'cal':(stamp(f'{year-1}-01-01'),stamp(f'{year-1}-07-01')),
            'selection':(stamp(f'{year-1}-07-01'),stamp(f'{year}-01-01')),
            'evaluation':(stamp(f'{year}-01-01'),stamp(f'{year+1}-01-01'))}
    subset_check(info['bounds'],{k:[a.isoformat(),b.isoformat()] for k,(a,b) in bounds.items()})
    parts={k:np.flatnonzero(regular&(times>=a)&(times<b)) for k,(a,b) in bounds.items()}
    eligible=native&(labels>=0)&(large>=0);expected={}
    for name in ('fit','cal'):
        p=parts[name];expected[name]=p[eligible[p]&(times[p]+pd.Timedelta(minutes=30)<bounds[name][1])]
        expected[name+'2']=expected[name][labels[expected[name]]!=2]
    saved=np.load(directory/'positions.npz')
    prior.require(set(saved.files)==set(expected),'Unexpected training memberships')
    for name,p in expected.items():np.testing.assert_array_equal(saved[name],p)
    side=context.price_action_side.to_numpy(int);models={}
    parent=read(prior.STUDY/f'fold_{year}'/'fit.json')
    for stage,p,target,columns in (
        ('stage1',expected['fit'],(labels!=2).astype(int),MOVE_FEATURES),
        ('stage2',expected['fit2'],(labels==side).astype(int),list(relative))):
        counts=np.bincount(target[p],minlength=2)
        subset_check(info[stage],dict(rows=len(p),class_counts=counts.tolist(),class_weights=(len(p)/(2*counts)).tolist(),
                                    parameters=parent[stage]['parameters']))
        model=xgb.XGBClassifier();model.load_model(directory/f'{stage}.json')
        prior.require(model.get_booster().feature_names==columns and model.get_booster().num_boosted_rounds()==180,'Model schema changed')
        prior.require(json.loads(model.get_booster().save_config())['learner']['objective']['name']=='binary:logistic','Objective changed')
        models['stage1_balanced' if stage=='stage1' else stage]=model
    cal,cal2=expected['cal'],expected['cal2']
    r1=models['stage1_balanced'].predict_proba(frame.iloc[cal][MOVE_FEATURES])[:,1]
    cont=models['stage2'].predict_proba(relative.iloc[cal2])[:,1]
    r2=np.where(side[cal2]==0,cont,1-cont)
    maps=dict(baseline=independent_calibration(r1,(labels[cal]!=2).astype(int),times[cal],'stage1',refit_on_audit=False),
              stage2=independent_calibration(r2,(labels[cal2]==0).astype(int),times[cal2],'stage2',refit_on_audit=False))
    subset_check(info['calibration'],maps)
    return models,maps,parts,bounds


def main():
    print('Independent corrected-input verification started.')
    hashes=evidence();output=OUTPUT/'independent_verification.json'
    if output.exists():
        receipt=read(output)
        prior.require(receipt['verification_passed'] and all(receipt['checks'].values()) and receipt['evidence_sha256']==hashes,'Verification evidence changed')
        print('Independent corrected-input verification already complete; hashes unchanged.')
        return
    record=read(OUTPUT/'protocol.json');check_hashes(ROOT,record['sources'])
    prior.require(record['corrected_metadata_sha256']==digest(STUDY/'corrected.json'),'Protocol input changed')
    done=read(OUTPUT/'study_complete.json')
    prior.require(done['experiments']==3 and done['registry_sha256']==digest(OUTPUT/'experiments.csv'),'Registry incomplete')
    data=input_data();registry=pd.read_csv(OUTPUT/'experiments.csv')
    for year in tqdm(YEARS,desc='Independent corrected-input replay',unit='fold'):
        models,maps,parts,bounds=models_and_periods(data,year)
        directory=OUTPUT/f'fold_{year}';frozen=read(directory/'frozen_selection.json');result=read(directory/'results.json')
        table=pd.read_csv(directory/'predictions.csv',float_precision='round_trip')
        original=pd.read_csv(prior.STUDY/f'fold_{year}'/'baseline'/'predictions.csv')
        np.testing.assert_array_equal(pd.to_datetime(table.timestamp,utc=True).to_numpy(),pd.to_datetime(original.timestamp,utc=True).to_numpy())
        np.testing.assert_array_equal(table.label,original.label)
        prior.audit_selection(data,models,maps,parts,bounds,'baseline',frozen)
        prior.audit_result(data,models,maps,parts['evaluation'],'baseline',frozen,result,table)
        row=registry.loc[registry.year==year].iloc[0].to_dict()
        # Registry has no capture_rate field; retain its independently recomputed value.
        row['capture_rate']=result['opportunities']['capture_rate']
        prior.audit_registry_row(row,result,include_stage1=False)
    prior.require(hashes==evidence(),'Evidence changed during audit')
    checks=('pre2026_source_and_artifact_integrity','independent_pre_feature_row_exclusion',
        'corrected_feature_cache_reproduced','independent_labels_and_causal_event_population',
        'identical_primary_evaluation_target_and_timeline','purged_training_and_balanced_weights',
        'prior_only_calibration_and_eight_policy_selection','loaded_model_closed_candle_replay',
        'independent_classification_frequency_and_opportunity_metrics','unchanged_acceptance')
    atomic_json(output,dict(verification_passed=True,checks={k:True for k in checks},
        checked_at_utc=datetime.now(timezone.utc).isoformat(),evidence_sha256=hashes,
        production_promoted=False,deployment_eligible=False,test_2026_used=False,
        limitations=['Retrospective development windows; untouched future confirmation still required.',
                    'Feature generator shared, but input row selection, labels, events, calibration, policy and metrics independently reconstructed.',
                    'Models replayed without refitting; source provenance, declared parameters and training memberships verified.']))
    print('Independent corrected-input verification complete. Receipt saved.')


if __name__=='__main__':main()
