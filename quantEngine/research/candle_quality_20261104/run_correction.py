"""One predeclared input-quality correction, unchanged models and outcome rules."""
from pathlib import Path
from importlib.metadata import version
import csv

import numpy as np
import pandas as pd
import xgboost as xgb
from tqdm.auto import tqdm

from entry_ai.artifacts import ROOT, digest
from entry_ai.features.classification import MOVE_FEATURES
from entry_ai.raw_events.common import read, atomic_json, check_hashes
from entry_ai.raw_events.core import periods
from entry_ai.raw_events.models import PARAMS, STAGE2_PARAMS, fit_binary, calibrate
from entry_ai.raw_events.reporting import evaluate
from entry_ai.decision.classification_policy import ConfidencePolicy
from entry_ai.evaluation.classification import acceptance
from research.directional_recovery_20261029.run import (
    STUDY as PARENT, fold_scores, choose_policy, verify_predictions,
)
from .preparation import load_corrected

STUDY = Path(__file__).resolve().parent
OUTPUT = STUDY / 'comparison'
PROTOCOL = dict(version='pre_feature_input_quality_v1', seed=42, years=[2023,2024,2025],
    changed='Remove off-minute source rows and exchange-confirmed 2022-04-09 mock session BEFORE feature generation',
    fixed='Architecture, 17 continuation features, model parameters, exact balanced weights, primary label rules, event detection, Q1 calibration/Q2 audit, eight policies, selection rank, cooldown, quality gates',
    chronology='Fit through Y-2; Q1 Y-1 calibration, Q2 audit, H2 policy; frozen Y evaluation, 30min purge',
    comparability='Require identical evaluation timestamps and primary labels versus prior baseline; no relabelled accuracy comparisons',
    scope='Only confirmed input defects; no blanket weekend deletion or price/outcome-dependent row filtering',
    holdout='2026 excluded; retrospective pre2026 development, not independent future confirmation',
    promotion='No quality-gate weakening. Separate input correctness from evidence of improved direction; require consistent quality/capture evidence for model replacement.')


def train(data, year):
    frame, _, regular, labels, large, context, relative, columns, native = data
    directory = OUTPUT / f'fold_{year}'
    directory.mkdir(parents=True, exist_ok=True)
    parts, bounds = periods(frame, regular, year)
    valid = native & (labels >= 0) & (large >= 0)
    fit = parts['fit']; fit = fit[valid[fit]]
    cal = parts['cal']; cal = cal[valid[cal]]
    fit2 = fit[labels[fit] != 2]; cal2 = cal[labels[cal] != 2]
    path = directory / 'fit.json'
    if path.exists():
        info = read(path); check_hashes(directory, info['hashes'])
        saved = np.load(directory / 'positions.npz')
        for name, values in dict(fit=fit, fit2=fit2, cal=cal, cal2=cal2).items():
            np.testing.assert_array_equal(saved[name], values)
        stage1 = xgb.XGBClassifier(); stage1.load_model(directory/'stage1.json')
        stage2 = xgb.XGBClassifier(); stage2.load_model(directory/'stage2.json')
    else:
        stage1, info1 = fit_binary(frame.iloc[fit][MOVE_FEATURES], (labels[fit] != 2).astype(int), PARAMS)
        side = context.price_action_side.to_numpy()
        stage2, info2 = fit_binary(relative.iloc[fit2][columns], (labels[fit2] == side[fit2]).astype(int), STAGE2_PARAMS)
        r1 = stage1.predict_proba(frame.iloc[cal][MOVE_FEATURES])[:,1]
        continuation = stage2.predict_proba(relative.iloc[cal2][columns])[:,1]
        r2 = np.where(side[cal2] == 0, continuation, 1-continuation)
        maps = dict(baseline=calibrate(r1, (labels[cal] != 2).astype(int), frame.timestamp.iloc[cal], 'stage1', refit_on_audit=False),
                    stage2=calibrate(r2, (labels[cal2] == 0).astype(int), frame.timestamp.iloc[cal2], 'stage2', refit_on_audit=False))
        stage1.save_model(directory/'stage1.json'); stage2.save_model(directory/'stage2.json')
        np.savez_compressed(directory/'positions.npz', fit=fit, fit2=fit2, cal=cal, cal2=cal2)
        info = dict(stage1=info1, stage2=info2, calibration=maps, direction_features=columns,
                    bounds={k:[a.isoformat(),b.isoformat()] for k,(a,b) in bounds.items()},
                    hashes={n:digest(directory/n) for n in ('stage1.json','stage2.json','positions.npz')})
        atomic_json(path, info)
    return (stage1, stage1, stage2, info, parts, bounds), directory


def evaluate_window(data, year):
    directory = OUTPUT / f'fold_{year}'
    if (directory/'complete.json').exists():
        check_hashes(directory, read(directory/'complete.json')['hashes'])
        return read(directory/'results.json')
    models, directory = train(data, year)
    frame, sessions, _, labels, _, context, _, _, native = data
    p = models[-2]['evaluation']
    # The input correction cannot earn apparent improvement by changing truth.
    old_path = PARENT / f'fold_{year}' / 'baseline'
    check_hashes(old_path, read(old_path/'complete.json')['hashes'])
    old = pd.read_csv(old_path/'predictions.csv')
    if not pd.DatetimeIndex(pd.to_datetime(old.timestamp,utc=True)).as_unit('ns').equals(pd.DatetimeIndex(frame.timestamp.iloc[p]).as_unit('ns')):
        raise ValueError('Evaluation timeline changed; a matched comparator is required')
    np.testing.assert_array_equal(old.label, labels[p], err_msg='Primary evaluation labels changed')
    frozen_path = directory/'frozen_selection.json'
    if not frozen_path.exists():
        atomic_json(frozen_path, choose_policy(data, models, 'baseline'))
    frozen = read(frozen_path)
    move, call = fold_scores(data, models, p, 'baseline')
    metrics, table, _ = evaluate(frame, sessions, p, labels, move, call,
        ConfidencePolicy(**frozen['policy']), context.iloc[p], exposure_positions=p, native_mask=native[p])
    checks = verify_predictions(data,p,table,metrics,frozen['policy'],move,call)
    checks['same_evaluation_labels_and_timestamps'] = True
    metrics.update(year=year, variant='corrected_inputs', deployment_eligible=False)
    for profile in ('active_moves','setup_sniper'):
        metrics[profile+'_acceptance'] = acceptance(metrics['actionable'],metrics['stage1_native'],profile)
    table['as_of'] = pd.to_datetime(table.timestamp,utc=True)+pd.Timedelta(minutes=1)
    table.to_csv(directory/'predictions.csv',index=False,float_format='%.17g')
    atomic_json(directory/'results.json',metrics)
    atomic_json(directory/'verification.json',dict(verification_passed=all(checks.values()),checks=checks,
                scope='Research policy/metrics checks; full artifact audit still required'))
    files=('stage1.json','stage2.json','positions.npz','fit.json','frozen_selection.json','predictions.csv','results.json','verification.json')
    atomic_json(directory/'complete.json',dict(status='complete',hashes={n:digest(directory/n) for n in files}))
    return metrics


def main():
    print('Corrected-input comparison started.')
    OUTPUT.mkdir(exist_ok=True)
    data = load_corrected()
    record = dict(protocol=PROTOCOL,
        sources={str(p.relative_to(ROOT)):digest(p) for p in (Path(__file__),STUDY/'preparation.py',PARENT/'run.py')},
        corrected_metadata_sha256=digest(STUDY/'corrected.json'),
        parent_protocol_sha256=digest(PARENT/'protocol.json'),
        versions={n:version(n) for n in ('numpy','pandas','xgboost','scikit-learn','joblib')})
    if (OUTPUT/'protocol.json').exists() and read(OUTPUT/'protocol.json') != record:
        raise ValueError('Changed study source/protocol; preserve valid results')
    atomic_json(OUTPUT/'protocol.json',record)
    rows=[]
    for year in tqdm(PROTOCOL['years'],desc='Corrected input comparisons',unit='fold'):
        r=evaluate_window(data,year); a,f,o=r['actionable'],r['frequency'],r['opportunities']
        rows.append(dict(year=year,variant='corrected_inputs',events=a['signal_count'],calls=a['signal_counts']['CALL'],
            puts=a['signal_counts']['PUT'],sessions=f['observed_regular_sessions'],events_per_session=f['mean_events_per_session'],
            strict=a['strict_directional_precision'],resolved=a['resolved_directional_precision'],captured=o['captured'],
            opportunities=o['opportunity_count'],stage2_auc=r['stage2_native']['roc_auc'],artifact_path=str(OUTPUT/f'fold_{year}'),
            status='research_complete_pending_full_audit'))
        with (OUTPUT/'experiments.csv').open('w',newline='',encoding='utf-8') as stream:
            writer=csv.DictWriter(stream,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)
    atomic_json(OUTPUT/'study_complete.json',dict(status='complete',experiments=3,registry_sha256=digest(OUTPUT/'experiments.csv'),
        production_promoted=False,test_2026_used=False))
    print('Corrected-input comparison complete: '+str(OUTPUT))


if __name__=='__main__':main()
