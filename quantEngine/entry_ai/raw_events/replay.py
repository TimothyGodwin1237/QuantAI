"""Separate frozen 2026 historical replay and post-prediction scoring CLI."""
import argparse
from datetime import datetime, timezone
from pathlib import Path
import numpy as np
import pandas as pd
from entry_ai.artifacts import ROOT,digest
from .common import read,atomic_json,check_hashes
from .workflow_data import build_dataset,load_dataset,load_market_inputs,outcome_labels,stamp
from .workflow_config import DATA_ROOT,START,CUTOFF,EVALUATION_END
from .workflow_verify import frozen_integrity,verify,dataset_inputs,verify_predictions
from .workflow import add_acceptance
from .prediction import load_models,predict_frame
from .reporting import evaluate
from entry_ai.evaluation.actionable import regular_session_mask
import joblib

def replay(directory):
    directory=Path(directory).resolve()
    development=frozen_integrity(directory)
    verify(directory)  # MUST precede all evaluation queries, including options.
    freeze_sha=digest(directory/'freeze.json')
    output=directory/'evaluation_2026'
    output.mkdir(exist_ok=True)
    if (output/'verification.json').exists():
        verify_evaluation(directory)
        return output
    if not (output/'started.json').exists():
        atomic_json(output/'started.json',dict(started_at_utc=datetime.now(timezone.utc).isoformat(),freeze_sha256=freeze_sha))
    elif read(output/'started.json')['freeze_sha256']!=freeze_sha:
        raise ValueError('Cannot resume evaluation for a changed model')
    dataset=output/'inputs'
    build_dataset(dataset,START,EVALUATION_END,prefix=development)
    frame,sessions,metadata=load_dataset(dataset)
    _,snapshots,_=load_market_inputs(dataset)
    models=load_models(directory)
    table,context,relative,native,options=predict_frame(frame,sessions,snapshots,models,start=stamp(CUTOFF),stop=stamp(EVALUATION_END))
    if table.empty:raise ValueError('No eligible regular-session 2026 candles')
    prediction_path=output/'inference_predictions.csv'
    if not (output/'predictions_sealed.json').exists():
        table.to_csv(prediction_path,index=False,float_format='%.17g')
        atomic_json(output/'predictions_sealed.json',dict(sealed_at_utc=datetime.now(timezone.utc).isoformat(),
            predictions_sha256=digest(prediction_path),freeze_sha256=freeze_sha,
            dataset_directory=str(dataset.relative_to(ROOT)),dataset_sha256=digest(dataset/'dataset.json'),
            rows=len(table),first_timestamp=table.timestamp.iloc[0],last_timestamp=table.timestamp.iloc[-1],
            outcome_columns_present=False))
    sealed=read(output/'predictions_sealed.json')
    if sealed['predictions_sha256']!=digest(prediction_path) or sealed['freeze_sha256']!=freeze_sha:
        raise ValueError('Sealed predictions changed')
    saved=pd.read_csv(prediction_path)
    for name in ('move_score','call_score','raw_move_score','raw_call_score','decision','actionable_event'):
        np.testing.assert_allclose(table[name],saved[name],rtol=1e-10,atol=1e-12)
    # No labels exist on the evaluation path until immutable predictions are sealed.
    labels,large=outcome_labels(frame,sessions,regular_session_mask(frame.timestamp))
    p=table.position.to_numpy()
    metrics,scored,_=evaluate(frame,sessions,p,labels,table.move_score.to_numpy(),table.call_score.to_numpy(),models[3],
        context.iloc[p],exposure_positions=p,native_mask=native[p],evaluation_stop=stamp(EVALUATION_END))
    for column in ('decision','actionable_event','raw_qualified','native_candidate','candidate_side'):
        np.testing.assert_array_equal(table[column],scored[column])
    for column in ('raw_move_score','raw_call_score','causal_side','as_of'):scored[column]=table[column]
    scored['auxiliary_label']=large[p]
    add_acceptance(metrics,scored,labels,large,native,p,table.move_score.to_numpy(),frame)
    scored.to_csv(output/'scored_predictions.csv',index=False,float_format='%.17g')
    validation=read(directory/'results.json')['selection']
    gates={phase:{profile:result[profile+'_acceptance'] for profile in ('active_moves','setup_sniper')}
           for phase,result in [('validation',validation),('test',metrics)]}
    quality=all(all(g.values()) for phase in gates.values() for g in phase.values())
    atomic_json(output/'results.json',dict(test_evaluated=True,final_test_metrics=metrics,acceptance=gates,
        status='historical_quality_passed' if quality else 'rejected_quality_gates',quality_checks_passed=quality,
        deployment_eligible=False,freeze_sha256=freeze_sha,scored_at_utc=datetime.now(timezone.utc).isoformat(),
        scope='2026 historical out-of-sample; previously inspected, not a blind holdout. No tuning or promotion.'))
    verify_evaluation(directory)
    return output

def verify_evaluation(directory):
    directory=Path(directory);development=frozen_integrity(directory)
    output=directory/'evaluation_2026'
    if (output/'verification.json').exists():
        receipt=read(output/'verification.json');check_hashes(ROOT,receipt['artifact_sha256'])
        if receipt.get('verification_passed') is not True or not all(receipt['checks'].values()):
            raise AssertionError('Incomplete evaluation verification')
        return receipt
    started=read(output/'started.json');sealed=read(output/'predictions_sealed.json');result=read(output/'results.json')
    if any(x['freeze_sha256']!=digest(directory/'freeze.json') for x in (started,sealed,result)):
        raise AssertionError('Frozen model changed during replay')
    freeze=read(directory/'freeze.json')
    if not (pd.Timestamp(freeze['frozen_at_utc'])<=pd.Timestamp(started['started_at_utc'])
            <=pd.Timestamp(sealed['sealed_at_utc'])<=pd.Timestamp(result['scored_at_utc'])):
        raise AssertionError('Freeze, replay, seal and scoring order violated')
    path=output/'inference_predictions.csv'
    if digest(path)!=sealed['predictions_sha256']:raise AssertionError('Sealed predictions changed')
    dataset=ROOT/sealed['dataset_directory']
    if digest(dataset/'dataset.json')!=sealed['dataset_sha256']:raise AssertionError('Evaluation dataset changed')
    metadata=read(dataset/'dataset.json')
    if metadata['prefix_dataset_sha256']!=digest(development/'dataset.json') or metadata['query_parameters']['start_inclusive']!=CUTOFF:
        raise AssertionError('Evaluation warmup must use original bounded development input')
    raw=pd.read_csv(path);scored=pd.read_csv(output/'scored_predictions.csv')
    if any('label' in key or 'outcome' in key for key in raw):raise AssertionError('Outcomes leaked into inference CSV')
    for name in raw:
        if name in ('timestamp','as_of','reason'):
            np.testing.assert_array_equal(raw[name],scored[name])
        else:np.testing.assert_allclose(raw[name],scored[name],rtol=1e-10,atol=1e-12)
    data=dataset_inputs(dataset,allow_evaluation=True)
    frame,sessions,times,dates,regular,*_=data
    positions=np.flatnonzero(regular&(times>=stamp(CUTOFF))&(times<stamp(EVALUATION_END)))
    verify_predictions(directory,data,positions,scored,result['final_test_metrics'],read(directory/'frozen_selection.json'))
    validation=read(directory/'results.json')['selection']
    expected={phase:{profile:metrics[profile+'_acceptance'] for profile in ('active_moves','setup_sniper')}
        for phase,metrics in [('validation',validation),('test',result['final_test_metrics'])]}
    if result['acceptance']!=expected or not result['test_evaluated'] or result['deployment_eligible']:
        raise AssertionError('Evaluation status/acceptance misreported')
    files=[directory/'freeze.json',output/'started.json',output/'predictions_sealed.json',path,
           output/'scored_predictions.csv',output/'results.json',dataset/'dataset.json',
           *[dataset/n for n in metadata['files']]]
    receipt=dict(verification_passed=True,test_evaluated=True,deployment_eligible=False,acceptance=expected,
        checked_at_utc=datetime.now(timezone.utc).isoformat(),
        checks={name:True for name in ('frozen_before_evaluation','predictions_sealed_before_outcome_labels',
            'unchanged_frozen_model_and_policy','same_development_warmup','evaluation_bounds',
            'independent_labels_and_lagged_options','independent_model_scores_and_causal_timing',
            'independent_policy_cooldown_and_deduplication','independent_metrics_and_opportunities','unchanged_acceptance')},
        artifact_sha256={str(p.relative_to(ROOT)):digest(p) for p in files},scope=result['scope'])
    atomic_json(output/'verification.json',receipt)
    return receipt

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run_dir',type=Path)
    parser.add_argument('--verify-only',action='store_true')
    args=parser.parse_args()
    print('Frozen historical evaluation started.',flush=True)
    result=verify_evaluation(args.run_dir) if args.verify_only else replay(args.run_dir)
    print(f'Frozen historical evaluation complete: {result if not isinstance(result,dict) else result["verification_passed"]}',flush=True)

if __name__=='__main__':main()
