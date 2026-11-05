"""Independent chronological audit for the bounded development workflow.

Uses independent label, calibration, policy, cooldown, metric and opportunity
implementations. Does not call the training selector or production reporter.
"""
from datetime import datetime, timezone
from pathlib import Path
from importlib.metadata import version
import joblib
import numpy as np
import pandas as pd
import xgboost as xgb
from entry_ai.artifacts import ROOT, digest
from entry_ai.features.classification import MODEL_INPUT_FEATURES, MOVE_FEATURES
from entry_ai.labeling.breakout import BreakoutConfig
from entry_ai.verify_classification_run import independent_labels, independent_acceptance
from .common import read, atomic_json, check_hashes
from .workflow_config import PROTOCOL
from .independent import (subset_check, independent_clock, independent_cusum, independent_expansion,
    independent_options_context, independent_policy, independent_deduplicate, independent_frequency,
    independent_opportunities, independent_calibration)
from .independent_metrics import independent_mapping, independent_signal_report, independent_direction_report
from .independent import raw_context
from .workflow_data import load_dataset,load_market_inputs
from .preprocessing_audit import verify_feature_sources

def dataset_inputs(directory, *, allow_evaluation=False):
    directory=Path(directory)
    metadata=read(directory/'dataset.json')
    check_hashes(directory,metadata['files'])
    for name,expected in metadata['versions'].items():
        if version(name)!=expected: raise AssertionError('Dependency version mismatch: '+name)
    frame,sessions,_=load_dataset(directory);sessions=np.asarray(sessions)
    times,_,dates,minute=independent_clock(frame.timestamp)
    cutoff=pd.Timestamp('2027-01-01' if allow_evaluation else '2026-01-01',tz='Asia/Kolkata')
    if len(frame)!=metadata['rows'] or times.min()<pd.Timestamp(metadata['start'],tz='Asia/Kolkata') or times.max()>=cutoff:
        raise AssertionError('Input bounds/row count violated')
    if metadata['stop_exclusive'] != ('2027-01-01' if allow_evaluation else '2026-01-01'):
        raise AssertionError('Wrong dataset query cutoff')
    raw_candles,snapshots,_=load_market_inputs(directory)
    raw_times=pd.DatetimeIndex(pd.to_datetime(raw_candles.timestamp,utc=True))
    if raw_times.min()<pd.Timestamp('2020-01-01',tz='Asia/Kolkata') or raw_times.max()>=cutoff:
        raise AssertionError('Raw database extract crossed allowed bounds')
    if not allow_evaluation and metadata['query_parameters']!={'start_inclusive':'2020-01-01','stop_exclusive':'2026-01-01'}:
        raise AssertionError('Training query must exclude evaluation data')
    if (frame[['open','high','low','close']].to_numpy(float)<=0).any() or (frame.volume<0).any():
        raise AssertionError('Invalid prices/volume survived cleaning')
    verify_feature_sources(raw_candles,frame,sessions,metadata)
    options=independent_options_context(times,snapshots,cutoff=cutoff)
    regular=(minute>=555)&(minute<930)
    available=np.isfinite(frame[MODEL_INPUT_FEATURES].to_numpy(float)).all(axis=1)&options.option_context_available.to_numpy(bool)&(minute>=570)&(minute<=899)
    labels=independent_labels(frame,pd.Series(sessions),np.arange(len(frame)),BreakoutConfig(**PROTOCOL['primary_label']))
    right=np.minimum(np.arange(len(frame))+24,len(frame)-1);labels[~regular|~regular[right]]=-1
    large=independent_expansion(frame,sessions)
    raw,_=independent_cusum(frame)
    context,relative,native,population=raw_context(frame,options,available,raw)
    return frame,sessions,times,dates,regular,labels,large,raw,context,relative,native,population

def model_scores(directory, frame, relative, native, context, positions):
    info=read(Path(directory)/'fit.json')
    models=[]
    for name,features in [('stage1',MOVE_FEATURES),('stage2',list(relative))]:
        model=xgb.XGBClassifier();model.load_model(Path(directory)/f'{name}.json')
        if model.get_booster().feature_names!=features or model.get_booster().num_boosted_rounds()!=180:
            raise AssertionError('Saved feature schema or model round count changed')
        models.append(model)
    p=np.asarray(positions);mask=native[p];actual=p[mask]
    r1=np.zeros(len(p));r2=np.full(len(p),.5)
    if len(actual):
        r1[mask]=models[0].predict_proba(frame.iloc[actual][MOVE_FEATURES])[:,1]
        continuation=models[1].predict_proba(relative.iloc[actual])[:,1]
        r2[mask]=np.where(context.price_action_side.to_numpy()[actual]==0,continuation,1-continuation)
    move=independent_mapping(r1,info['calibration']['stage1']);call=independent_mapping(r2,info['calibration']['stage2'])
    move[~mask]=0.;call[~mask]=.5
    return move,call,r1,r2,models

def verify_predictions(directory, data, positions, table, result, frozen):
    frame,sessions,times,dates,regular,labels,large,raw_cusum,context,relative,native,population=data
    p=positions;side=context.price_action_side.to_numpy(int)
    move,call,r1,r2,_=model_scores(directory,frame,relative,native,context,p)
    np.testing.assert_array_equal(table.position,p)
    if not pd.DatetimeIndex(pd.to_datetime(table.timestamp,utc=True)).equals(times[p]):raise AssertionError('CSV timing differs')
    if not pd.DatetimeIndex(pd.to_datetime(table.as_of,utc=True)).equals(times[p]+pd.Timedelta(minutes=1)):
        raise AssertionError('Prediction must follow candle close')
    for column,values in dict(label=labels[p],auxiliary_label=large[p],causal_side=side[p],candidate_side=raw_cusum[p],native_candidate=native[p]).items():
        np.testing.assert_array_equal(table[column],values,err_msg=column)
    for column,values in dict(move_score=move,call_score=call,raw_move_score=r1,raw_call_score=r2).items():
        np.testing.assert_allclose(table[column],values,rtol=1e-10,atol=1e-12,err_msg=column)
    raw,pred,trace=independent_policy(move,call,p,sessions[p],frozen['policy'],context.iloc[p])
    for name,mask in population.items():
        if np.any((raw!=2)&~mask[p]):raise AssertionError('Native eligibility contradicted')
        trace['gate_masks']['population.'+name]=mask[p]
    event=independent_deduplicate(times[p],pred,24)
    for column,values in dict(raw_qualified=raw,decision=pred,actionable_event=event).items():
        np.testing.assert_array_equal(table[column],values,err_msg=column)
    known=labels[p]>=0;native_known=known&native[p];native_moves=native_known&(labels[p]!=2)
    subset_check(result,dict(prediction_rows=len(p),known_primary_rows=int(known.sum()),unknown_primary_rows=int((~known).sum()),
        native_candidate_rows=int(native[p].sum()),unknown_label_post_policy_signals=int(np.sum(~known&(pred!=2))),
        unknown_label_actionable_events=int(np.sum(~known&(event!=2))),policy=frozen['policy'],policy_ordered_funnel=trace['ordered_funnel']))
    for field,values in [('raw_qualified',raw),('post_policy',pred),('actionable',event)]:
        metrics=independent_signal_report(labels[p][known],values[known],sessions[p][known])
        for name in ('CALL','PUT'):metrics['per_side'][name].update(recall=metrics['per_class'][name]['recall'],actual_support=metrics['per_class'][name]['support'])
        metrics.update(confusion_matrix_order=['CALL','PUT','NO_TRADE'],confusion_matrix_axes='rows=actual; columns=predicted')
        subset_check(result[field],metrics)
    for field,target,score,names in [('stage1_native',(labels[p][native_known]!=2).astype(int),move[native_known],['NO_TRADE','MOVE']),
            ('stage2_native',(labels[p][native_moves]==0).astype(int),call[native_moves],['PUT','CALL'])]:
        metrics=independent_direction_report(target,score)
        if names!=['PUT','CALL']:
            metrics['per_class']={name:metrics['per_class'][old] for old,name in zip(('PUT','CALL'),names)}
            metrics['confusion_matrix_order']=names
            for b in metrics['calibration_bins']:b['positive_frequency']=b.pop('call_frequency')
        subset_check(result[field],metrics)
    valid=native_known&(large[p]>=0)
    stage1=independent_direction_report((labels[p][valid]!=2).astype(int),move[valid])
    subset_check(result['stage1_training_target_report'],stage1)
    metrics=independent_signal_report(labels[p][known],event[known],dates[p][known])
    for profile in ('active_moves','setup_sniper'):subset_check(result[profile+'_acceptance'],independent_acceptance(metrics,stage1,profile))
    frequency=independent_frequency(times[p],pred,raw,times[p])
    counts=np.array([r['actionable_events'] for r in frequency['daily']]);rng=np.random.default_rng(271024)
    means=counts[rng.integers(0,len(counts),size=(2000,len(counts)))].mean(axis=1)
    frequency['mean_events_per_session_bootstrap_95']=np.quantile(means,[.025,.975]).tolist()
    subset_check(result['frequency'],frequency)
    subset_check(result['opportunities'],independent_opportunities(frame,sessions,p,labels[p],event,raw_cusum[p],trace))

def frozen_integrity(directory):
    directory=Path(directory).resolve()
    if not directory.is_relative_to(ROOT/'artifacts/entry_ai'):raise ValueError('Invalid model directory')
    frozen=read(directory/'freeze.json')
    if frozen['status']!='frozen':raise AssertionError('Model not frozen')
    check_hashes(directory,frozen['hashes'])
    inputs=read(directory/'inputs.json')
    check_hashes(ROOT,inputs['source_hashes'])
    dataset=ROOT/inputs['dataset_directory']
    if dataset.resolve()!=directory/'inputs':raise AssertionError('Input path escaped its model directory')
    if digest(dataset/'dataset.json')!=inputs['dataset_sha256']:raise AssertionError('Dataset changed')
    if read(directory/'protocol.json')!=PROTOCOL:raise AssertionError('Protocol changed')
    if inputs['protocol_sha256']!=digest(directory/'protocol.json'):raise AssertionError('Protocol hash differs')
    return dataset

def verify(directory):
    directory=Path(directory).resolve();dataset=frozen_integrity(directory)
    output=directory/'verification.json'
    if output.exists():
        receipt=read(output)
        check_hashes(ROOT,receipt['artifact_sha256'])
        if receipt['verification_passed'] is not True or not all(receipt['checks'].values()):raise AssertionError('Incomplete verification')
        return receipt
    data=dataset_inputs(dataset)
    frame,sessions,times,dates,regular,labels,large,raw,context,relative,native,population=data
    info=read(directory/'fit.json');frozen=read(directory/'frozen_selection.json')
    if len(relative.columns)!=17:raise AssertionError('Relative feature contract changed')
    side=context.price_action_side.to_numpy(int)
    stamp=lambda s:pd.Timestamp(s,tz='Asia/Kolkata')
    bounds={'fit':(stamp('2020-01-01'),stamp('2025-01-01')),
            'cal':(stamp('2025-01-01'),stamp('2025-07-01')),
            'selection':(stamp('2025-07-01'),stamp('2026-01-01'))}
    parts={name:np.flatnonzero(regular&(times>=a)&(times<b)) for name,(a,b) in bounds.items()}
    eligible=native&(labels>=0)&(large>=0);expected={}
    for phase in ('fit','cal'):
        p=parts[phase];p=p[eligible[p]&(times[p]+pd.Timedelta(minutes=30)<bounds[phase][1])]
        expected[phase]=p;expected[phase+'2']=p[labels[p]!=2]
    with np.load(directory/'training_positions.npz',allow_pickle=False) as archive:
        if set(archive.files)!=set(expected):raise AssertionError('Unexpected population groups')
        for name,p in expected.items():np.testing.assert_array_equal(archive[name],p,err_msg=name)
    target1=(labels!=2).astype(int);target2=(labels==side).astype(int)
    for stage,p,target in [('stage1',expected['fit'],target1),('stage2',expected['fit2'],target2)]:
        counts=np.bincount(target[p],minlength=2)
        subset_check(info[stage],dict(rows=len(p),class_counts=counts.tolist(),class_weights=(len(p)/(2*counts)).tolist(),parameters=PROTOCOL[stage+'_parameters']))
    subset_check(info,dict(move_features=MOVE_FEATURES,direction_features=list(relative),
        input_cache_sha256=read(dataset/'dataset.json')['features_sha256'],options_cache_sha256=read(dataset/'dataset.json')['options_sha256'],
        protocol_sha256=digest(directory/'protocol.json'),stage1_target='primary_move',
        direction_target='primary_label equals causal event side; only primary move rows',
        fit_first_timestamp=times[expected['fit'][0]].isoformat(),fit_last_timestamp=times[expected['fit'][-1]].isoformat(),
        cal_first_timestamp=times[expected['cal'][0]].isoformat(),cal_last_timestamp=times[expected['cal'][-1]].isoformat()))
    cal,cal2=expected['cal'],expected['cal2']
    _,_,r1,_,_=model_scores(directory,frame,relative,native,context,cal)
    _,_,_,r2,_=model_scores(directory,frame,relative,native,context,cal2)
    for stage,raw_score,target,p in [('stage1',r1,target1[cal],cal),('stage2',r2,(labels[cal2]==0).astype(int),cal2)]:
        subset_check(info['calibration'][stage],independent_calibration(raw_score,target,times[p],stage,refit_on_audit=False))
    p=parts['selection'];move,call,_,_,_=model_scores(directory,frame,relative,native,context,p)
    bullish=call[native[p]&(side[p]==0)];bearish=1-call[native[p]&(side[p]==1)]
    if min(len(bullish),len(bearish))<30:raise AssertionError('Insufficient quantile population')
    known=(labels[p]>=0)&(times[p]+pd.Timedelta(minutes=30)<bounds['selection'][1]);candidates=[]
    for move_floor in (.5,.6):
        for q in (0.,.5,.75,.9):
            policy=dict(move_threshold=move_floor,call_threshold=max(.55,float(np.quantile(bullish,q))),put_threshold=max(.55,float(np.quantile(bearish,q))),
                minimum_direction_margin=.1,cooldown_bars=24,reversal_cooldown_bars=24,confirmation_bars=1,direction_source='price_action',
                minimum_price_strength=.75,maximum_price_strength=None,require_trend_alignment=False,require_structural_alignment=False,
                block_chop_windows=False,require_setup_event=False,max_extension_from_vwap_atr=None,max_consecutive_bars=None)
            _,pred,_=independent_policy(move,call,p,sessions[p],policy,context.iloc[p])
            metrics=independent_signal_report(labels[p][known],pred[known],dates[p][known])
            n=metrics['signal_count'];mean=n/len(set(dates[p]));resolved=metrics['resolved_signal_count']
            support=resolved>=100 and n>0 and min(metrics['signal_counts'].values())>=.15*n
            coverage=2<=mean<=3;quality=metrics['strict_directional_precision']>=.55 and (metrics['resolved_directional_precision'] or 0)>=.8
            rank=[bool(quality and support and coverage),bool(support and coverage),bool(support),
                (metrics['strict_precision_wilson_95'] or [0])[0],metrics['strict_directional_precision'],-abs(mean-2.5)]
            candidates.append(dict(policy=policy,quantile=q,bullish_quantile_rows=len(bullish),bearish_quantile_rows=len(bearish),metrics=metrics,rank=rank))
    chosen=max(range(8),key=lambda i:candidates[i]['rank'])
    subset_check(frozen,dict(candidates=candidates,selected_index=chosen,policy=candidates[chosen]['policy'],
        selection_first=times[p[0]].isoformat(),selection_last=times[p[-1]].isoformat(),protocol_sha256=digest(directory/'protocol.json'),
        selection_status='meets_quality_support_coverage' if candidates[chosen]['rank'][0] else 'diagnostic_fallback_failed_objectives'))
    result=read(directory/'results.json')
    if result['test_evaluated'] or result['deployment_eligible']:raise AssertionError('Training must not claim test evaluation or approval')
    verify_predictions(directory,data,p,pd.read_csv(directory/'selection_predictions.csv'),result['selection'],frozen)
    files=[directory/'freeze.json',directory/'protocol.json',directory/'inputs.json',dataset/'dataset.json',
           *[directory/n for n in read(directory/'freeze.json')['hashes']],
           *[dataset/n for n in read(dataset/'dataset.json')['files']]]
    receipt=dict(verification_passed=True,checked_at_utc=datetime.now(timezone.utc).isoformat(),test_evaluated=False,
        deployment_eligible=False,checks={name:True for name in (
        'source_and_artifact_integrity','dependency_versions','bounded_database_inputs','versioned_pre_feature_source_eligibility','pre2026_boundaries_and_purging',
        'unchanged_primary_label','independent_auxiliary_labels','independent_option_context_and_cusum',
        'raw_event_population_without_premodel_spacing','balanced_continuation_targets_and_parameters',
        'q1_calibration_q2_audit_without_refit','prior_only_eight_policy_selection','saved_model_score_and_timing_replay',
        'final_cooldown_and_unique_actionable_events','directional_metrics_and_frequency',
        'unique_opportunity_matching_and_gate_attribution','unchanged_acceptance')},
        validation_acceptance={k:result['selection'][k+'_acceptance'] for k in ('active_moves','setup_sniper')},
        artifact_sha256={str(p.relative_to(ROOT)):digest(p) for p in files},
        scope='Independent development integrity audit; quality gates are separate. No 2026 loaded.')
    atomic_json(output,receipt)
    return receipt
