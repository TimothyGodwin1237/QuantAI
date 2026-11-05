"""Train the unchanged raw-event learners on bounded 2020-2025 development data."""
from datetime import datetime, timezone
from pathlib import Path
import numpy as np
import pandas as pd
from tqdm.auto import tqdm
from entry_ai.artifacts import ROOT, digest
from entry_ai.decision.classification_policy import ConfidencePolicy, confidence_decisions
from entry_ai.evaluation.classification import acceptance
from .common import atomic_json, read, check_hashes
from .workflow_config import PROTOCOL
from .workflow_data import ensure_development_data, causal_inputs, outcome_labels, development_periods
from .core import representation, train_or_load, scores
from .models import policy_candidates, selection_rank
from .metrics import signal_metrics, binary_report
from .reporting import evaluate
from .preprocessing import resolve_version

def source_hashes():
    return {str(p.relative_to(ROOT)): digest(p) for p in sorted((ROOT/'entry_ai').rglob('*.py'))}

def add_acceptance(metrics, predictions, labels, large, native, positions, move, frame):
    valid = native[positions] & (labels[positions]>=0) & (large[positions]>=0)
    stage1 = binary_report((labels[positions][valid]!=2).astype(int), move[valid])
    known = labels[positions]>=0
    dates = pd.to_datetime(frame.timestamp.iloc[positions], utc=True).dt.tz_convert('Asia/Kolkata').dt.date
    primary = signal_metrics(labels[positions][known], predictions.actionable_event.to_numpy()[known], dates.to_numpy()[known])
    metrics['stage1_training_target_report'] = stage1
    for profile in ('active_moves','setup_sniper'):
        metrics[profile+'_acceptance'] = acceptance(primary, stage1, profile)

def run(directory):
    directory = Path(directory).resolve()
    if not directory.is_relative_to(ROOT/'artifacts/entry_ai'):
        raise ValueError('Models must be saved under artifacts/entry_ai')
    directory.mkdir(parents=True, exist_ok=True)
    if (directory/'freeze.json').exists():
        check_hashes(directory, read(directory/'freeze.json')['hashes'])
        check_hashes(ROOT, read(directory/'inputs.json')['source_hashes'])
        return directory
    if (directory/'protocol.json').exists() and read(directory/'protocol.json') != PROTOCOL:
        raise ValueError('Cannot resume a different protocol')
    atomic_json(directory/'protocol.json', PROTOCOL)
    dataset = ensure_development_data(directory)
    inputs = dict(dataset_directory=str(dataset.relative_to(ROOT)), dataset_sha256=digest(dataset/'dataset.json'),
        protocol_sha256=digest(directory/'protocol.json'), source_hashes=source_hashes(),
        versions=read(dataset/'dataset.json')['versions'])
    if (directory/'inputs.json').exists() and read(directory/'inputs.json') != inputs:
        raise ValueError('Resume inputs/source changed; preserve this run and start a new directory')
    atomic_json(directory/'inputs.json', inputs)
    metadata=read(dataset/'dataset.json')
    atomic_json(directory/'options_context.json', {'cache_sha256': metadata['options_sha256']})
    frame,sessions,options,regular,available,raw = causal_inputs(dataset)
    labels,large = outcome_labels(frame,sessions,regular)
    context,relative,columns,native = representation(frame,options,available,raw,'raw_cusum')
    parts,bounds = development_periods(frame,regular)
    with tqdm(total=3, desc='Training raw-event development model', unit='stage') as progress:
        m1,m2,info = train_or_load(directory,frame,sessions,relative,columns,native,labels,large,context,parts,
            'raw_cusum',directory,input_cache_sha256=metadata['features_sha256'],refit_on_audit=False)
        progress.update()
        positions=parts['selection']
        move,call,raw1,raw2=scores(frame,relative,columns,native,context,positions,m1,m2,info)
        times=pd.to_datetime(frame.timestamp.iloc[positions],utc=True)
        dates=times.dt.tz_convert('Asia/Kolkata').dt.date
        known=(labels[positions]>=0)&(times+pd.Timedelta(minutes=30)<bounds['selection'][1]).to_numpy()
        candidates=policy_candidates(move,call,native[positions],context.iloc[positions],False)
        for candidate in candidates:
            policy=ConfidencePolicy(**candidate['policy'])
            decisions=confidence_decisions(move,call,positions,sessions.iloc[positions],policy,context=context.iloc[positions])
            candidate['metrics']=signal_metrics(labels[positions][known],decisions[known],dates.to_numpy()[known])
            candidate['rank']=selection_rank(candidate['metrics'],dates.nunique())
        chosen=max(range(len(candidates)),key=lambda i:candidates[i]['rank'])
        frozen=dict(policy=candidates[chosen]['policy'],selected_index=chosen,candidates=candidates,
            selection_first=times.iloc[0],selection_last=times.iloc[-1],
            selection_status='meets_quality_support_coverage' if candidates[chosen]['rank'][0] else 'diagnostic_fallback_failed_objectives',
            protocol_sha256=digest(directory/'protocol.json'))
        atomic_json(directory/'frozen_selection.json',frozen)
        progress.update()
        metrics,predictions,_=evaluate(frame,sessions,positions,labels,move,call,ConfidencePolicy(**frozen['policy']),
            context.iloc[positions],exposure_positions=positions,native_mask=native[positions])
        predictions['raw_move_score']=raw1;predictions['raw_call_score']=raw2
        predictions['auxiliary_label']=large[positions];predictions['causal_side']=context.price_action_side.to_numpy()[positions]
        predictions['as_of']=times.to_numpy()+pd.Timedelta(minutes=1)
        add_acceptance(metrics,predictions,labels,large,native,positions,move,frame)
        predictions.to_csv(directory/'selection_predictions.csv',index=False,float_format='%.17g')
        atomic_json(directory/'results.json',{'selection':metrics,'test_evaluated':False,'deployment_eligible':False})
        progress.update()
    check_hashes(ROOT,inputs['source_hashes'])
    names=['protocol.json','inputs.json','options_context.json','stage1.json','stage2.json','fit.json',
           'training_positions.npz','frozen_selection.json','selection_predictions.csv','results.json']
    atomic_json(directory/'freeze.json',dict(status='frozen',frozen_at_utc=datetime.now(timezone.utc).isoformat(),
        development_stop_exclusive='2026-01-01',hashes={name:digest(directory/name) for name in names}))
    return directory

def publish(directory, receipt):
    directory=Path(directory).resolve()
    if not receipt['verification_passed'] or not all(receipt['checks'].values()):
        raise ValueError('Independent verification required')
    fit=read(directory/'fit.json');result=read(directory/'results.json')['selection']
    preprocessing_version=resolve_version(read(directory/'inputs/dataset.json'))
    gates={profile:result[profile+'_acceptance'] for profile in ('active_moves','setup_sniper')}
    quality=all(all(g.values()) for g in gates.values())
    metadata=dict(architecture='raw_event_v2',run_id=directory.name,model_files={'stage1':'stage1.json','stage2':'stage2.json'},
        move_features=fit['move_features'],direction_features=fit['direction_features'],direction_target=fit['direction_target'],
        calibration=fit['calibration'],periods=PROTOCOL['periods'],supported_replay={'from_date':'2020-01-01','to_date':'2026-12-31'},
        replay_scope='Available historical database dates; 2020–2025 development replay, 2026 historical out-of-sample.',
        storage_version='compact_model_inputs_v1',preprocessing_version=preprocessing_version)
    atomic_json(directory/'metadata.json',metadata)
    manifest=dict(**metadata,configuration=PROTOCOL,symbol='NIFTY',offline_only=True,
        verification_passed=True,deployment_eligible=False,test_evaluated=False,
        status='awaiting_historical_evaluation' if quality else 'rejected_validation',
        quality_checks_passed=quality,validation_acceptance=gates,
        validation_metrics=result['actionable'],validation_frequency=result['frequency'],final_test_metrics=None,
        selected_policy=read(directory/'frozen_selection.json')['policy'],
        fit_first_timestamp=fit['fit_first_timestamp'],fit_last_timestamp=fit['fit_last_timestamp'],
        data_directory=read(directory/'inputs.json')['dataset_directory'],
        data_manifest_sha256=read(directory/'inputs.json')['dataset_sha256'],
        freeze_sha256=digest(directory/'freeze.json'),verification_sha256=digest(directory/'verification.json'),
        metadata_sha256=digest(directory/'metadata.json'),artifact_hashes=read(directory/'freeze.json')['hashes'])
    atomic_json(directory/'manifest.json',manifest)
