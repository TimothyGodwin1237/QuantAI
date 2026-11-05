"""One-factor Stage2 weighting comparisons; reuse completed baseline models.

No label, feature, architecture, gate, Stage1 or policy-grid changes. Fixed
overlap-uniqueness and 365-day half-life hypotheses were not in the prior log.
"""
from copy import deepcopy
from pathlib import Path
from importlib.metadata import version
import csv
import numpy as np
import pandas as pd
import xgboost as xgb
from tqdm.auto import tqdm

from entry_ai.artifacts import ROOT, digest
from entry_ai.decision.classification_policy import ConfidencePolicy
from entry_ai.evaluation.classification import acceptance
from entry_ai.raw_events.models import STAGE2_PARAMS, calibrate
from entry_ai.raw_events.common import read, atomic_json, check_hashes
from entry_ai.raw_events.reporting import evaluate
from .run import STUDY, input_data, fit_fold, fold_scores, choose_policy, verify_predictions

OUTPUT = STUDY / 'stage2_weights'
VARIANTS = ('overlap_uniqueness', 'recent_half_life')
PROTOCOL = dict(version='stage2_weights_v1', years=[2023,2024,2025],variants=list(VARIANTS),
    seed=42, cutoff_exclusive='2026-01-01', half_life_calendar_days=365., uniqueness_horizon=24,
    balancing='Normalize per-class weight sums exactly to n/2 after causal training-population weights',
    fixed='Baseline Stage1, fixed primary target, 17 relative features, XGBoost parameters, calibration algorithm, policy grid and gates',
    chronology='Same matched windows as Stage1 study; all weights derive solely from each fitting fold',
    no_combination='No combination of weights or probability candidates selected from evaluation outcomes',
    status='Retrospective research; no 2026 selection or promotion solely on these windows')


def balanced_event_weights(positions, targets, timestamps, *, mode, horizon=24, half_life_days=365.):
    """Weight training events, then restore exact equal aggregate class weight."""
    positions = np.asarray(positions)
    targets = np.asarray(targets)
    times = pd.DatetimeIndex(pd.to_datetime(timestamps,utc=True))
    if (positions.ndim!=1 or positions.shape!=targets.shape or len(times)!=len(positions)
            or not np.issubdtype(positions.dtype,np.integer) or not len(positions)
            or np.any(np.diff(positions)<=0) or positions[0]<0 or set(np.unique(targets))!={0,1}
            or not times.is_monotonic_increasing or not times.is_unique or times.hasnans
            or times.max()>=pd.Timestamp('2026-01-01',tz='Asia/Kolkata')):
        raise ValueError('Ordered, matched, pre-2026 training events and both classes required')
    if mode=='overlap_uniqueness':
        if isinstance(horizon,bool) or not isinstance(horizon,int) or horizon<1:
            raise ValueError('Positive integer horizon required')
        # Training windows [entry+1, entry+horizon] only. Source caller has
        # already purged session gaps and split boundaries through valid labels.
        offset=positions[0];starts=positions-offset+1;ends=starts+horizon
        delta=np.zeros(int(ends[-1])+1,float)
        np.add.at(delta,starts,1.);np.add.at(delta,ends,-1.)
        concurrency=np.cumsum(delta)
        inverse=np.divide(1.,concurrency,out=np.zeros_like(concurrency),where=concurrency>0)
        prefix=np.r_[0.,np.cumsum(inverse)]
        raw=(prefix[ends]-prefix[starts])/horizon
    elif mode=='recent_half_life':
        if not np.isfinite(half_life_days) or half_life_days<=0:
            raise ValueError('Positive finite half-life required')
        age=np.asarray((times.max()-times).total_seconds())/86400.
        raw=np.exp2(-age/half_life_days)
    else:
        raise ValueError('Unknown training weight mode')
    weights=np.empty(len(raw),float)
    for side in (0,1):
        mask=targets==side;weights[mask]=raw[mask]/raw[mask].sum()*len(raw)/2
    if not np.isfinite(weights).all() or np.any(weights<=0):
        raise ValueError('Training weights must be positive and finite')
    return weights,raw


def train(data,models,year,variant):
    frame,_,_,labels,_,context,relative,columns,_=data
    directory=OUTPUT/f'fold_{year}'/variant;directory.mkdir(parents=True,exist_ok=True)
    positions=np.load(STUDY/f'fold_{year}'/'positions.npz');fit2=positions['fit2'];cal2=positions['cal2']
    info=deepcopy(models[3]);target=(labels[fit2]==context.price_action_side.to_numpy()[fit2]).astype(int)
    weights,raw_weights=balanced_event_weights(fit2,target,frame.timestamp.iloc[fit2],mode=variant)
    if (directory/'fit.json').exists():
        record=read(directory/'fit.json');check_hashes(directory,record['hashes'])
        stage2=xgb.XGBClassifier();stage2.load_model(directory/'stage2.json')
    else:
        stage2=xgb.XGBClassifier(**STAGE2_PARAMS).fit(relative.iloc[fit2][columns],target,sample_weight=weights)
        continuation=stage2.predict_proba(relative.iloc[cal2][columns])[:,1]
        call=np.where(context.price_action_side.to_numpy()[cal2]==0,continuation,1-continuation)
        mapping=calibrate(call,(labels[cal2]==0).astype(int),frame.timestamp.iloc[cal2],'stage2',refit_on_audit=False)
        stage2.save_model(directory/'stage2.json')
        np.savez_compressed(directory/'weights.npz',positions=fit2,targets=target,weights=weights,raw_weights=raw_weights)
        record=dict(variant=variant,calibration=mapping,rows=len(fit2),parameters=STAGE2_PARAMS,
            class_weight_sums=[float(weights[target==side].sum()) for side in (0,1)],
            effective_sample_size=float(weights.sum()**2/np.sum(weights**2)),
            raw_weight_range=[float(raw_weights.min()),float(raw_weights.max())],
            hashes={name:digest(directory/name) for name in ('stage2.json','weights.npz')})
        atomic_json(directory/'fit.json',record)
    info['calibration']['stage2']=record['calibration']
    return (models[0],models[1],stage2,info,*models[-2:]),directory


def run_variant(data,models,year,variant):
    directory=OUTPUT/f'fold_{year}'/variant
    if (directory/'complete.json').exists():
        check_hashes(directory,read(directory/'complete.json')['hashes']);return read(directory/'results.json')
    models,directory=train(data,models,year,variant)
    frame,sessions,_,labels,_,context,_,_,native=data
    frozen_path=directory/'frozen_selection.json'
    if not frozen_path.exists():atomic_json(frozen_path,choose_policy(data,models,'baseline'))
    frozen=read(frozen_path);p=models[-2]['evaluation'];move,call=fold_scores(data,models,p,'baseline')
    metrics,table,_=evaluate(frame,sessions,p,labels,move,call,ConfidencePolicy(**frozen['policy']),context.iloc[p],exposure_positions=p,native_mask=native[p])
    checks=verify_predictions(data,p,table,metrics,frozen['policy'],move,call)
    metrics.update(year=year,variant=variant,deployment_eligible=False)
    for profile in ('active_moves','setup_sniper'):
        metrics[profile+'_acceptance']=acceptance(metrics['actionable'],metrics['stage1_native'],profile)
    table['as_of']=pd.to_datetime(table.timestamp,utc=True)+pd.Timedelta(minutes=1)
    table.to_csv(directory/'predictions.csv',index=False,float_format='%.17g')
    atomic_json(directory/'results.json',metrics)
    atomic_json(directory/'verification.json',dict(verification_passed=all(checks.values()),checks=checks,
        scope='Research policy/metrics checks only; complete audit required'))
    atomic_json(directory/'complete.json',dict(status='complete',hashes={n:digest(directory/n) for n in
        ('stage2.json','weights.npz','fit.json','frozen_selection.json','predictions.csv','results.json','verification.json')}))
    return metrics


def main():
    print('Stage2 training-weight investigation started.')
    OUTPUT.mkdir(exist_ok=True)
    record=dict(protocol=PROTOCOL,sources={str(p.relative_to(ROOT)):digest(p) for p in [Path(__file__),STUDY/'run.py']},
        parent_protocol_sha256=digest(STUDY/'protocol.json'))
    if (OUTPUT/'protocol.json').exists() and read(OUTPUT/'protocol.json')!=record:
        raise ValueError('Study source/protocol changed; preserve valid results')
    atomic_json(OUTPUT/'protocol.json',record)
    data=input_data();rows=[]
    with tqdm(total=6,desc='Stage2 weighting comparisons',unit='experiment') as bar:
        for year in PROTOCOL['years']:
            models=fit_fold(data,year)
            for variant in VARIANTS:
                r=run_variant(data,models,year,variant);a,f,o=r['actionable'],r['frequency'],r['opportunities']
                rows.append(dict(year=year,variant=variant,events=a['signal_count'],calls=a['signal_counts']['CALL'],
                    puts=a['signal_counts']['PUT'],sessions=f['observed_regular_sessions'],events_per_session=f['mean_events_per_session'],
                    strict=a['strict_directional_precision'],resolved=a['resolved_directional_precision'],
                    captured=o['captured'],opportunities=o['opportunity_count'],capture_rate=o['capture_rate'],stage2_auc=r['stage2_native']['roc_auc'],
                    artifact_path=str(OUTPUT/f'fold_{year}'/variant),status='verified_research_complete'))
                with (OUTPUT/'experiments.csv').open('w',newline='',encoding='utf-8') as stream:
                    writer=csv.DictWriter(stream,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)
                bar.update()
    atomic_json(OUTPUT/'study_complete.json',dict(status='complete',experiments=6,
        registry_sha256=digest(OUTPUT/'experiments.csv'),production_promoted=False,test_2026_used=False))
    print('Stage2 training-weight investigation complete. Results saved under '+str(OUTPUT))


if __name__=='__main__':main()
