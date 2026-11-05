"""Predeclared Stage1 probability experiment. Never reads the inspected 2026 set.

The existing production model, labels, Stage2 and acceptance remain unchanged.
All outputs are isolated from production discovery and resumable by checksums.
"""
from copy import deepcopy
from dataclasses import asdict
from importlib.metadata import version
from pathlib import Path
import argparse
import csv
import json

import joblib
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, log_loss
import xgboost as xgb
from tqdm.auto import tqdm

from entry_ai.artifacts import ROOT, digest
from entry_ai.decision.classification_policy import ConfidencePolicy, confidence_decisions
from entry_ai.evaluation.classification import acceptance
from entry_ai.features.classification import MOVE_FEATURES
from entry_ai.training.classifiers import EntryClassifiers
from entry_ai.raw_events.common import atomic_json, read, check_hashes
from entry_ai.raw_events.core import representation, periods
from entry_ai.raw_events.models import PARAMS, STAGE2_PARAMS, fit_binary, calibrate, policy_candidates, selection_rank
from entry_ai.raw_events.workflow_data import causal_inputs, outcome_labels
from entry_ai.raw_events.reporting import evaluate, aggregate_predictions
from entry_ai.raw_events.metrics import signal_metrics
from entry_ai.raw_events.independent import independent_policy, independent_deduplicate
from entry_ai.raw_events.independent_metrics import independent_mapping, independent_signal_report

STUDY = Path(__file__).resolve().parent
BASELINE = ROOT / 'artifacts/entry_ai/model_2026-10-29_(14.04.34)'
VARIANTS = ('baseline', 'natural_probability', 'natural_weighting')
PROTOCOL = dict(
    version='stage1_probability_audit_v1', seed=42, years=[2023, 2024, 2025],
    variants=list(VARIANTS), data_cutoff_exclusive='2026-01-01',
    chronological_protocol='Fit through Y-2; Q1 Y-1 calibration; Q2 audit; H2 policy; Y evaluation',
    baseline='Balanced Stage1 and existing calibration with fixed-0.5 BA guard',
    natural_probability='Same Stage1 model; natural-prior Q1 sigmoid accepted using Q2 Brier/log loss',
    natural_weighting='Same natural-prior calibration rule; Stage1 fitted with unit sample weights',
    fixed=['primary labels', 'event population', 'Stage2 models and calibration', 'features',
           'eight policy candidates', 'policy ranking', 'cooldown', 'opportunity definition', 'acceptance'],
    promotion='No threshold/gate changes. Require consistent directional precision and opportunity capture '
              'improvement across all three windows, adequate samples and paired uncertainty evidence. '
              'Better calibration alone is not a directional improvement or deployment acceptance.',
    holdout='All windows are retrospective development. 2026 excluded, future blind evidence still needed.',
)


def natural_calibration(scores, targets, times):
    """Fit only Q1, audit only Q2, compare proper scores without an operating cutoff."""
    scores = np.asarray(scores, float)
    targets = np.asarray(targets)
    times = pd.DatetimeIndex(pd.to_datetime(times, utc=True))
    local = times.tz_convert('Asia/Kolkata')
    if (scores.ndim != 1 or scores.shape != targets.shape or len(scores) != len(times) or not len(scores)
            or not np.isfinite(scores).all() or np.any((scores < 0) | (scores > 1))
            or not np.isin(targets, [0, 1]).all() or not times.is_monotonic_increasing
            or not times.is_unique or times.hasnans or len(np.unique(local.year)) != 1
            or local.year[0] >= 2026 or (local.month > 6).any()):
        raise ValueError('Expected aligned, ordered, pre-2026 H1 calibration data')
    targets = targets.astype(int)
    year = local.year[0]
    boundary = pd.Timestamp(f'{year}-04-01', tz='Asia/Kolkata')
    stop = pd.Timestamp(f'{year}-07-01', tz='Asia/Kolkata')
    if ((times + pd.Timedelta(minutes=30)) >= stop).any():
        raise ValueError('Calibration horizon crosses reserve boundary')
    fit = np.asarray(times + pd.Timedelta(minutes=30) < boundary)
    audit = np.asarray(times >= boundary)
    result = dict(method='identity', mapping_fit_rows=int(fit.sum()), audit_rows=int(audit.sum()),
                  audit_start=boundary.isoformat(), purge_minutes=30, refit_on_audit=False)
    if min(fit.sum(), audit.sum()) < 100 or any(len(np.unique(targets[m])) < 2 for m in (fit, audit)):
        return result
    clipped = np.clip(scores, 1e-7, 1 - 1e-7)
    logits = np.log(clipped / (1 - clipped))
    model = LogisticRegression(C=1., solver='lbfgs').fit(logits[fit, None], targets[fit])
    mapped = model.predict_proba(logits[audit, None])[:, 1]
    slope, intercept = float(model.coef_[0, 0]), float(model.intercept_[0])
    result.update(raw_brier=brier_score_loss(targets[audit], scores[audit]),
                  mapped_brier=brier_score_loss(targets[audit], mapped),
                  raw_log_loss=log_loss(targets[audit], scores[audit]),
                  mapped_log_loss=log_loss(targets[audit], mapped),
                  audited_slope=slope, audited_intercept=intercept)
    if slope > 0 and result['mapped_brier'] < result['raw_brier'] and result['mapped_log_loss'] < result['raw_log_loss']:
        result.update(method='sigmoid', slope=slope, intercept=intercept)
    return result


def input_data():
    """Use frozen development snapshot, not the DB or any evaluation folder."""
    provenance = read(STUDY / 'provenance.json')
    check_hashes(BASELINE, provenance['baseline_hashes'])
    sources = read(BASELINE / 'inputs.json')['source_hashes']
    check_hashes(ROOT, sources)
    cache = STUDY / 'development.joblib'
    receipt = STUDY / 'development.json'
    if receipt.exists():
        info = read(receipt)
        check_hashes(STUDY, info['hashes'])
        if info['sources'] != sources:
            raise ValueError('Cache source mismatch')
        data = joblib.load(cache)
    else:
        frame, sessions, options, regular, available, raw = causal_inputs(BASELINE / 'inputs')
        labels, large = outcome_labels(frame, sessions, regular)
        context, relative, columns, native = representation(frame, options, available, raw, 'raw_cusum')
        data = (frame, sessions, regular, labels, large, context, relative, columns, native)
        joblib.dump(data, cache, compress=3)
        atomic_json(receipt, dict(sources=sources, hashes={cache.name: digest(cache)},
                                 rows=len(frame), last_timestamp=frame.timestamp.iloc[-1]))
    if pd.to_datetime(data[0].timestamp, utc=True).max() >= pd.Timestamp('2026-01-01', tz='Asia/Kolkata'):
        raise ValueError('2026 is excluded from this experiment')
    return data


def fit_fold(data, year):
    frame, sessions, regular, labels, large, context, relative, columns, native = data
    directory = STUDY / f'fold_{year}'
    directory.mkdir(exist_ok=True)
    parts, bounds = periods(frame, regular, year)
    valid = native & (labels >= 0) & (large >= 0)
    fit = parts['fit']; fit = fit[valid[fit]]
    fit2 = fit[labels[fit] != 2]
    cal = parts['cal']; cal = cal[valid[cal]]
    cal2 = cal[labels[cal] != 2]
    if (directory / 'fit.json').exists():
        info = read(directory / 'fit.json'); check_hashes(directory, info['hashes'])
        models = []
        for name in ('stage1_balanced', 'stage1_natural', 'stage2'):
            model = xgb.XGBClassifier(); model.load_model(directory / f'{name}.json'); models.append(model)
        return (*models, info, parts, bounds)
    stage1, info1 = fit_binary(frame.iloc[fit][MOVE_FEATURES], (labels[fit] != 2).astype(int), PARAMS)
    natural = xgb.XGBClassifier(**PARAMS).fit(frame.iloc[fit][MOVE_FEATURES], (labels[fit] != 2).astype(int))
    stage2, info2 = fit_binary(relative.iloc[fit2][columns],
        (labels[fit2] == context.price_action_side.to_numpy()[fit2]).astype(int), STAGE2_PARAMS)
    r1 = stage1.predict_proba(frame.iloc[cal][MOVE_FEATURES])[:, 1]
    rn = natural.predict_proba(frame.iloc[cal][MOVE_FEATURES])[:, 1]
    continuation = stage2.predict_proba(relative.iloc[cal2][columns])[:, 1]
    r2 = np.where(context.price_action_side.to_numpy()[cal2] == 0, continuation, 1-continuation)
    maps = dict(baseline=calibrate(r1, (labels[cal] != 2).astype(int), frame.timestamp.iloc[cal], 'stage1', refit_on_audit=False),
        natural_probability=natural_calibration(r1, (labels[cal] != 2).astype(int), frame.timestamp.iloc[cal]),
        natural_weighting=natural_calibration(rn, (labels[cal] != 2).astype(int), frame.timestamp.iloc[cal]),
        stage2=calibrate(r2, (labels[cal2] == 0).astype(int), frame.timestamp.iloc[cal2], 'stage2', refit_on_audit=False))
    for name, model in [('stage1_balanced', stage1), ('stage1_natural', natural), ('stage2', stage2)]:
        model.save_model(directory / f'{name}.json')
    np.savez_compressed(directory / 'positions.npz', fit=fit, fit2=fit2, cal=cal, cal2=cal2)
    info = dict(stage1=info1, stage2=info2, calibration=maps,
        bounds={name: [a.isoformat(), b.isoformat()] for name, (a, b) in bounds.items()},
        hashes={name: digest(directory/name) for name in ('stage1_balanced.json','stage1_natural.json','stage2.json','positions.npz')})
    atomic_json(directory / 'fit.json', info)
    return stage1, natural, stage2, info, parts, bounds


def fold_scores(data, models, positions, variant):
    frame, _, _, _, _, context, relative, columns, native = data
    stage1, natural, stage2, info = models[:4]
    mask = native[positions]; p = positions[mask]
    raw_move = np.zeros(len(positions)); raw_call = np.full(len(positions), .5)
    raw_move[mask] = (natural if variant == 'natural_weighting' else stage1).predict_proba(frame.iloc[p][MOVE_FEATURES])[:,1]
    continuation = stage2.predict_proba(relative.iloc[p][columns])[:,1]
    raw_call[mask] = np.where(context.price_action_side.to_numpy()[p] == 0, continuation, 1-continuation)
    move = EntryClassifiers.apply_calibration(raw_move, info['calibration'][variant])
    call = EntryClassifiers.apply_calibration(raw_call, info['calibration']['stage2'])
    np.testing.assert_allclose(move, independent_mapping(raw_move, info['calibration'][variant]), rtol=1e-12, atol=1e-12)
    np.testing.assert_allclose(call, independent_mapping(raw_call, info['calibration']['stage2']), rtol=1e-12, atol=1e-12)
    move[~mask]=0.; call[~mask]=.5
    return move, call


def choose_policy(data, models, variant):
    frame, sessions, _, labels, _, context, _, _, native = data
    parts, bounds = models[-2:]; p = parts['selection']
    times = pd.to_datetime(frame.timestamp.iloc[p], utc=True)
    dates = times.dt.tz_convert('Asia/Kolkata').dt.date
    known = (labels[p] >= 0) & (times + pd.Timedelta(minutes=30) < bounds['selection'][1]).to_numpy()
    move, call = fold_scores(data, models, p, variant)
    candidates = policy_candidates(move, call, native[p], context.iloc[p], False)
    for c in candidates:
        predictions = confidence_decisions(move, call, p, sessions.iloc[p], ConfidencePolicy(**c['policy']), context=context.iloc[p])
        c['metrics'] = signal_metrics(labels[p][known], predictions[known], dates.to_numpy()[known])
        c['rank'] = selection_rank(c['metrics'], dates.nunique())
    chosen = max(range(len(candidates)), key=lambda i: candidates[i]['rank'])
    return dict(policy=candidates[chosen]['policy'], selected_index=chosen, candidates=candidates,
                selection_stop_exclusive=bounds['selection'][1].isoformat())


def verify_predictions(data, positions, table, metrics, policy, move, call):
    frame, sessions, _, labels, _, context, _, _, _ = data
    raw, decision, _ = independent_policy(move, call, positions, np.asarray(sessions)[positions], policy, context.iloc[positions])
    events = independent_deduplicate(pd.to_datetime(frame.timestamp.iloc[positions], utc=True), decision, 24)
    np.testing.assert_array_equal(table.raw_qualified, raw)
    np.testing.assert_array_equal(table.decision, decision)
    np.testing.assert_array_equal(table.actionable_event, events)
    known = labels[positions] >= 0
    dates = pd.to_datetime(frame.timestamp.iloc[positions], utc=True).dt.tz_convert('Asia/Kolkata').dt.date.to_numpy()
    actual = independent_signal_report(labels[positions][known], events[known], dates[known])
    for name in ('signal_count', 'strict_directional_precision', 'resolved_directional_precision', 'confusion_matrix'):
        np.testing.assert_allclose(actual[name], metrics['actionable'][name], rtol=1e-12, atol=1e-12)
    return dict(independent_policy=True, independent_cooldown=True, independent_signal_metrics=True,
                pre2026_evaluation=True, unchanged_labels=True, unchanged_acceptance=True)


def run_variant(data, models, year, variant):
    frame, sessions, _, labels, _, context, _, _, native = data
    directory = STUDY / f'fold_{year}' / variant
    directory.mkdir(exist_ok=True)
    done = directory / 'complete.json'
    if done.exists():
        check_hashes(directory, read(done)['hashes'])
        return read(directory / 'results.json')
    frozen_path = directory / 'frozen_selection.json'
    if not frozen_path.exists():
        atomic_json(frozen_path, choose_policy(data, models, variant))
    frozen = read(frozen_path); policy = ConfidencePolicy(**frozen['policy'])
    p = models[-2]['evaluation']; move, call = fold_scores(data, models, p, variant)
    metrics, table, _ = evaluate(frame, sessions, p, labels, move, call, policy, context.iloc[p],
        exposure_positions=p, native_mask=native[p])
    checks = verify_predictions(data, p, table, metrics, frozen['policy'], move, call)
    for profile in ('active_moves', 'setup_sniper'):
        metrics[profile + '_acceptance'] = acceptance(metrics['actionable'], metrics['stage1_native'], profile)
    metrics['deployment_eligible'] = False
    metrics['variant'] = variant; metrics['year'] = year
    table['as_of'] = pd.to_datetime(table.timestamp, utc=True) + pd.Timedelta(minutes=1)
    table.to_csv(directory/'predictions.csv', index=False, float_format='%.17g')
    atomic_json(directory/'results.json', metrics)
    atomic_json(directory/'verification.json', dict(verification_passed=all(checks.values()), checks=checks,
        scope='Independent research policy/metric checks; not production deployment verification'))
    atomic_json(done, dict(status='complete', hashes={name:digest(directory/name) for name in
        ('frozen_selection.json','predictions.csv','results.json','verification.json')}))
    return metrics


def summarize(records):
    rows=[]
    for r in records:
        a,f,o,s=r['actionable'],r['frequency'],r['opportunities'],r['stage1_native']
        rows.append(dict(year=r['year'],variant=r['variant'],events=a['signal_count'],
            calls=a['signal_counts']['CALL'],puts=a['signal_counts']['PUT'],
            sessions=f['observed_regular_sessions'],events_per_session=f['mean_events_per_session'],
            strict=a['strict_directional_precision'],resolved=a['resolved_directional_precision'],
            captured=o['captured'],opportunities=o['opportunity_count'],capture_rate=o['capture_rate'],
            stage1_auc=s['roc_auc'],stage1_brier=s['brier_score'],stage1_log_loss=s['log_loss'],
            stage1_balanced_accuracy=s['balanced_accuracy'],stage2_auc=r['stage2_native']['roc_auc'],
            artifact_path=str(STUDY/f"fold_{r['year']}"/r['variant']),status='verified_research_complete'))
    with (STUDY/'experiments.csv').open('w',newline='',encoding='utf-8') as stream:
        writer=csv.DictWriter(stream,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)
    return rows


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--prepare-only',action='store_true');args=parser.parse_args()
    print('Stage1 probability investigation started.')
    code={str(p.relative_to(ROOT)):digest(p) for p in sorted((ROOT/'entry_ai').rglob('*.py'))}
    code[str(Path(__file__).relative_to(ROOT))]=digest(__file__)
    record=dict(protocol=PROTOCOL,source_hashes=code,versions={n:version(n) for n in ('numpy','pandas','xgboost','scikit-learn','joblib')})
    if (STUDY/'protocol.json').exists() and read(STUDY/'protocol.json')!=record:
        raise ValueError('Study source/config changed: create a new study, never overwrite valid results')
    atomic_json(STUDY/'protocol.json',record)
    data=input_data()
    if args.prepare_only:
        print('Development inputs prepared; no model fitting or 2026 access.');return
    records=[]
    with tqdm(total=len(PROTOCOL['years'])*len(VARIANTS),desc='Chronological comparisons',unit='experiment') as bar:
        for year in PROTOCOL['years']:
            models=fit_fold(data,year)
            for variant in VARIANTS:
                records.append(run_variant(data,models,year,variant));summarize(records);bar.update()
    atomic_json(STUDY/'study_complete.json',dict(status='complete',experiments=len(records),
        experiment_registry_sha256=digest(STUDY/'experiments.csv'),production_promoted=False,test_2026_used=False))
    print('Stage1 probability investigation complete. Results saved under '+str(STUDY))


if __name__=='__main__':main()
