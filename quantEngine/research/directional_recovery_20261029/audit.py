"""Independent audit of the completed, fixed pre-2026 probability study.

Does not import its trainer, selector, calibration function, or reporter. Reuses
the separately implemented production verification primitives. Fitted boosters
are reloaded, never refitted. Only the small Q1 calibration maps are reproduced.
The receipt binds the entire evidence chain and is separate from deployment.
"""
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path
import argparse
import json

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, log_loss
from tqdm.auto import tqdm
import xgboost as xgb

from entry_ai.artifacts import ROOT, digest
from entry_ai.features.classification import MOVE_FEATURES
from entry_ai.raw_events.common import atomic_json, check_hashes, read
from entry_ai.raw_events.independent import (
    independent_calibration, independent_deduplicate, independent_frequency,
    independent_opportunities, independent_policy, subset_check,
)
from entry_ai.raw_events.independent_metrics import (
    independent_direction_report, independent_mapping, independent_signal_report,
)
from entry_ai.raw_events.workflow_verify import dataset_inputs
from entry_ai.verify_classification_run import independent_acceptance

STUDY = Path(__file__).resolve().parent
BASELINE = ROOT / 'artifacts/entry_ai/model_2026-10-29_(14.04.34)'
YEARS = (2023, 2024, 2025)
VARIANTS = ('baseline', 'natural_probability', 'natural_weighting')
WEIGHT_VARIANTS = ('overlap_uniqueness', 'recent_half_life')


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def evidence_files(include_weights=False):
    """Refuse incomplete work; hash both fold parents and every child receipt."""
    paths = [STUDY / name for name in ('protocol.json', 'provenance.json',
             'development.json', 'development.joblib', 'experiments.csv', 'study_complete.json', 'run.py')]
    for year in YEARS:
        fold = STUDY / f'fold_{year}'
        paths += [fold / name for name in ('fit.json', 'positions.npz',
                  'stage1_balanced.json', 'stage1_natural.json', 'stage2.json')]
        for variant in VARIANTS:
            directory = fold / variant
            marker = directory / 'complete.json'
            require(marker.is_file(), f'Incomplete experiment: {directory}')
            completed = read(marker)
            require(completed['status'] == 'complete', f'Incomplete receipt: {marker}')
            check_hashes(directory, completed['hashes'])
            paths += [marker, *[directory / name for name in completed['hashes']]]
    require(all(p.is_file() for p in paths), 'Missing study evidence')
    record = read(STUDY / 'protocol.json')
    paths += [ROOT / name for name in record['source_hashes']]
    provenance = read(STUDY / 'provenance.json')
    paths += [BASELINE / name for name in provenance['baseline_hashes']]
    if include_weights:
        root = STUDY / 'stage2_weights'
        paths += [STUDY / 'run_weights.py', *[root / name for name in
                  ('protocol.json', 'study_complete.json', 'experiments.csv')]]
        for year in YEARS:
            for variant in WEIGHT_VARIANTS:
                directory = root / f'fold_{year}' / variant
                marker = directory / 'complete.json'
                require(marker.is_file(), f'Incomplete weighting experiment: {directory}')
                record = read(marker)
                require(record['status'] == 'complete', 'Weighting experiment incomplete')
                check_hashes(directory, record['hashes'])
                paths += [marker, *[directory / name for name in record['hashes']]]
        require(all(p.is_file() for p in paths), 'Missing weighting study evidence')
    return {str(p.relative_to(ROOT)): digest(p) for p in sorted(set(paths))}


def natural_mapping(raw, target, times):
    """Independent Q1 estimator and Q2 proper-score audit; no audit refit."""
    raw, target = np.asarray(raw, float), np.asarray(target, int)
    local = times.tz_convert('Asia/Kolkata')
    year = int(local.year[0])
    require(year < 2026 and np.all(local.year == year) and np.all(local.month <= 6),
            'Calibration is not a pre-2026 H1 reserve')
    boundary = pd.Timestamp(f'{year}-04-01', tz='Asia/Kolkata')
    stop = pd.Timestamp(f'{year}-07-01', tz='Asia/Kolkata')
    require(np.all(times + pd.Timedelta(minutes=30) < stop), 'Calibration boundary overlap')
    fit = np.asarray(times + pd.Timedelta(minutes=30) < boundary)
    audit = np.asarray(times >= boundary)
    result = dict(method='identity', mapping_fit_rows=int(fit.sum()), audit_rows=int(audit.sum()),
                  audit_start=boundary.isoformat(), purge_minutes=30, refit_on_audit=False)
    if min(fit.sum(), audit.sum()) < 100 or any(len(np.unique(target[m])) < 2 for m in (fit, audit)):
        return result
    clipped = np.clip(raw, 1e-7, 1-1e-7)
    predictor = np.log(clipped / (1-clipped))
    estimator = LogisticRegression(C=1., solver='lbfgs').fit(predictor[fit].reshape(-1, 1), target[fit])
    slope, intercept = float(estimator.coef_[0, 0]), float(estimator.intercept_[0])
    # Reconstruct audited probabilities algebraically, without the study helper.
    mapped = 1 / (1 + np.exp(-(slope * predictor[audit] + intercept)))
    result.update(raw_brier=float(brier_score_loss(target[audit], raw[audit])),
                  mapped_brier=float(brier_score_loss(target[audit], mapped)),
                  raw_log_loss=float(log_loss(target[audit], raw[audit])),
                  mapped_log_loss=float(log_loss(target[audit], mapped)),
                  audited_slope=slope, audited_intercept=intercept)
    if slope > 0 and result['mapped_brier'] < result['raw_brier'] and result['mapped_log_loss'] < result['raw_log_loss']:
        result.update(method='sigmoid', slope=slope, intercept=intercept)
    return result


def fold_models(data, year):
    frame, sessions, times, dates, regular, labels, large, raw, context, relative, native, population = data
    directory = STUDY / f'fold_{year}'
    info = read(directory / 'fit.json')
    check_hashes(directory, info['hashes'])
    stamp = lambda value: pd.Timestamp(value, tz='Asia/Kolkata')
    bounds = {'fit': (stamp('2020-08-03'), stamp(f'{year-1}-01-01')),
              'cal': (stamp(f'{year-1}-01-01'), stamp(f'{year-1}-07-01')),
              'selection': (stamp(f'{year-1}-07-01'), stamp(f'{year}-01-01')),
              'evaluation': (stamp(f'{year}-01-01'), stamp(f'{year+1}-01-01'))}
    subset_check(info['bounds'], {key: [a.isoformat(), b.isoformat()] for key, (a, b) in bounds.items()})
    parts = {key: np.flatnonzero(regular & (times >= a) & (times < b)) for key, (a, b) in bounds.items()}
    eligible = native & (labels >= 0) & (large >= 0)
    expected = {}
    for phase in ('fit', 'cal'):
        p = parts[phase]
        expected[phase] = p[eligible[p] & (times[p] + pd.Timedelta(minutes=30) < bounds[phase][1])]
        expected[phase+'2'] = expected[phase][labels[expected[phase]] != 2]
    with np.load(directory / 'positions.npz', allow_pickle=False) as positions:
        require(set(positions.files) == set(expected), 'Unexpected saved fitting groups')
        for name, p in expected.items():
            np.testing.assert_array_equal(positions[name], p, err_msg=name)
    side = context.price_action_side.to_numpy(int)
    for name, p, target in [('stage1', expected['fit'], (labels != 2).astype(int)),
                            ('stage2', expected['fit2'], (labels == side).astype(int))]:
        counts = np.bincount(target[p], minlength=2)
        subset_check(info[name], dict(rows=len(p), class_counts=counts.tolist(),
                                     class_weights=(len(p)/(2*counts)).tolist()))
    models = {}
    for name, features in [('stage1_balanced', MOVE_FEATURES), ('stage1_natural', MOVE_FEATURES),
                           ('stage2', list(relative))]:
        model = xgb.XGBClassifier()
        model.load_model(directory / f'{name}.json')
        require(model.get_booster().feature_names == features, f'Feature contract differs: {name}')
        require(model.get_booster().num_boosted_rounds() == 180, f'Booster rounds differ: {name}')
        require(json.loads(model.get_booster().save_config())['learner']['objective']['name'] == 'binary:logistic',
                f'Objective differs: {name}')
        models[name] = model
    cal, cal2 = expected['cal'], expected['cal2']
    balanced = models['stage1_balanced'].predict_proba(frame.iloc[cal][MOVE_FEATURES])[:, 1]
    natural = models['stage1_natural'].predict_proba(frame.iloc[cal][MOVE_FEATURES])[:, 1]
    continuation = models['stage2'].predict_proba(relative.iloc[cal2])[:, 1]
    direction = np.where(side[cal2] == 0, continuation, 1-continuation)
    mappings = dict(
        baseline=independent_calibration(balanced, (labels[cal] != 2).astype(int), times[cal], 'stage1', refit_on_audit=False),
        natural_probability=natural_mapping(balanced, (labels[cal] != 2).astype(int), times[cal]),
        natural_weighting=natural_mapping(natural, (labels[cal] != 2).astype(int), times[cal]),
        stage2=independent_calibration(direction, (labels[cal2] == 0).astype(int), times[cal2], 'stage2', refit_on_audit=False))
    subset_check(info['calibration'], mappings)
    return models, mappings, parts, bounds


def predict(data, models, mappings, p, variant):
    frame, _, _, _, _, _, _, _, context, relative, native, _ = data
    valid = native[p]
    actual = p[valid]
    move = np.zeros(len(p)); call = np.full(len(p), .5)
    move[valid] = models['stage1_natural' if variant == 'natural_weighting' else 'stage1_balanced'].predict_proba(
        frame.iloc[actual][MOVE_FEATURES])[:, 1]
    continuation = models['stage2'].predict_proba(relative.iloc[actual])[:, 1]
    call[valid] = np.where(context.price_action_side.to_numpy()[actual] == 0, continuation, 1-continuation)
    move = independent_mapping(move, mappings[variant]); call = independent_mapping(call, mappings['stage2'])
    move[~valid] = 0.; call[~valid] = .5
    return move, call


def audit_selection(data, models, mappings, parts, bounds, variant, frozen):
    _, sessions, times, dates, _, labels, _, _, context, _, native, _ = data
    p = parts['selection']; move, call = predict(data, models, mappings, p, variant)
    sides = context.price_action_side.to_numpy()[p]
    bullish, bearish = call[native[p] & (sides == 0)], 1-call[native[p] & (sides == 1)]
    require(min(len(bullish), len(bearish)) >= 30, 'Directional quantile population too small')
    known = (labels[p] >= 0) & (times[p] + pd.Timedelta(minutes=30) < bounds['selection'][1])
    candidates = []
    for threshold in (.5, .6):
        for quantile in (0., .5, .75, .9):
            policy = dict(move_threshold=threshold,
                call_threshold=max(.55, float(np.quantile(bullish, quantile))),
                put_threshold=max(.55, float(np.quantile(bearish, quantile))),
                minimum_direction_margin=.1, cooldown_bars=24, reversal_cooldown_bars=24,
                confirmation_bars=1, direction_source='price_action', minimum_price_strength=.75,
                maximum_price_strength=None, require_trend_alignment=False, require_structural_alignment=False,
                block_chop_windows=False, require_setup_event=False, max_extension_from_vwap_atr=None,
                max_consecutive_bars=None)
            _, pred, _ = independent_policy(move, call, p, sessions[p], policy, context.iloc[p])
            metrics = independent_signal_report(labels[p][known], pred[known], dates[p][known])
            n = metrics['signal_count']; mean = n/len(set(dates[p]))
            support = metrics['resolved_signal_count'] >= 100 and n > 0 and min(metrics['signal_counts'].values()) >= .15*n
            coverage = 2 <= mean <= 3
            quality = metrics['strict_directional_precision'] >= .55 and (metrics['resolved_directional_precision'] or 0) >= .8
            rank = [bool(quality and support and coverage), bool(support and coverage), bool(support),
                    (metrics['strict_precision_wilson_95'] or [0])[0], metrics['strict_directional_precision'], -abs(mean-2.5)]
            candidates.append(dict(policy=policy, quantile=quantile, bullish_quantile_rows=len(bullish),
                                   bearish_quantile_rows=len(bearish), metrics=metrics, rank=rank))
    selected = max(range(8), key=lambda i: candidates[i]['rank'])
    subset_check(frozen, dict(policy=candidates[selected]['policy'], selected_index=selected,
                             candidates=candidates, selection_stop_exclusive=bounds['selection'][1].isoformat()))


def audit_result(data, models, mappings, p, variant, frozen, result, table):
    frame, sessions, times, dates, _, labels, _, raw_cusum, context, _, native, population = data
    move, call = predict(data, models, mappings, p, variant)
    np.testing.assert_array_equal(table.position, p)
    require(pd.DatetimeIndex(pd.to_datetime(table.timestamp, utc=True)).equals(times[p]), 'Prediction timestamps differ')
    require(pd.DatetimeIndex(pd.to_datetime(table.as_of, utc=True)).equals(times[p]+pd.Timedelta(minutes=1)),
            'Decision timing differs from closed candle timing')
    for field, expected in dict(label=labels[p], native_candidate=native[p], candidate_side=raw_cusum[p]).items():
        np.testing.assert_array_equal(table[field], expected, err_msg=field)
    np.testing.assert_allclose(table.move_score, move, rtol=1e-10, atol=1e-12)
    np.testing.assert_allclose(table.call_score, call, rtol=1e-10, atol=1e-12)
    raw, decision, trace = independent_policy(move, call, p, sessions[p], frozen['policy'], context.iloc[p])
    for name, mask in population.items():
        require(not np.any((raw != 2) & ~mask[p]), f'Invalid qualified population: {name}')
        trace['gate_masks']['population.'+name] = mask[p]
    event = independent_deduplicate(times[p], decision, 24)
    for name, expected in dict(raw_qualified=raw, decision=decision, actionable_event=event).items():
        np.testing.assert_array_equal(table[name], expected, err_msg=name)
    known = labels[p] >= 0; nk = known & native[p]; nm = nk & (labels[p] != 2)
    subset_check(result, dict(prediction_rows=len(p), known_primary_rows=int(known.sum()),
        unknown_primary_rows=int((~known).sum()), native_candidate_rows=int(native[p].sum()),
        unknown_label_post_policy_signals=int(np.sum(~known & (decision != 2))),
        unknown_label_actionable_events=int(np.sum(~known & (event != 2))),
        policy=frozen['policy'], policy_ordered_funnel=trace['ordered_funnel'], deployment_eligible=False))
    for field, values in [('raw_qualified', raw), ('post_policy', decision), ('actionable', event)]:
        report = independent_signal_report(labels[p][known], values[known], sessions[p][known])
        for name in ('CALL', 'PUT'):
            report['per_side'][name].update(recall=report['per_class'][name]['recall'],
                                            actual_support=report['per_class'][name]['support'])
        report.update(confusion_matrix_order=['CALL', 'PUT', 'NO_TRADE'], confusion_matrix_axes='rows=actual; columns=predicted')
        subset_check(result[field], report)
    stage1 = independent_direction_report((labels[p][nk] != 2).astype(int), move[nk])
    stage2 = independent_direction_report((labels[p][nm] == 0).astype(int), call[nm])
    stage1['per_class'] = {new: stage1['per_class'][old] for old, new in zip(('PUT', 'CALL'), ('NO_TRADE', 'MOVE'))}
    stage1['confusion_matrix_order'] = ['NO_TRADE', 'MOVE']
    for row in stage1['calibration_bins']:
        row['positive_frequency'] = row.pop('call_frequency')
    subset_check(result['stage1_native'], stage1); subset_check(result['stage2_native'], stage2)
    for profile in ('active_moves', 'setup_sniper'):
        subset_check(result[profile+'_acceptance'], independent_acceptance(result['actionable'], stage1, profile))
    frequency = independent_frequency(times[p], decision, raw, times[p])
    counts = np.array([day['actionable_events'] for day in frequency['daily']])
    rng = np.random.default_rng(271024)
    means = counts[rng.integers(0, len(counts), size=(2000, len(counts)))].mean(axis=1)
    frequency['mean_events_per_session_bootstrap_95'] = np.quantile(means, [.025, .975]).tolist()
    subset_check(result['frequency'], frequency)
    subset_check(result['opportunities'], independent_opportunities(frame, sessions, p, labels[p], event, raw_cusum[p], trace))


def weighted_models(data, baseline_models, baseline_mappings, year, variant):
    """Reconstruct weighting independently; reload only the changed booster."""
    frame, _, times, _, _, labels, _, _, context, relative, _, _ = data
    directory = STUDY / 'stage2_weights' / f'fold_{year}' / variant
    record = read(directory / 'fit.json'); check_hashes(directory, record['hashes'])
    parent = read(STUDY / f'fold_{year}' / 'fit.json')
    require(record['parameters'] == parent['stage2']['parameters'], 'Weighting changed model parameters')
    with np.load(STUDY / f'fold_{year}' / 'positions.npz', allow_pickle=False) as positions:
        fit, cal = positions['fit2'], positions['cal2']
    target = (labels[fit] == context.price_action_side.to_numpy()[fit]).astype(int)
    if variant == 'overlap_uniqueness':
        # Count covering intervals with ordered endpoint searches, instead of
        # the trainer's dense difference/prefix arrays.
        raw = np.zeros(len(fit), float)
        starts, ends = fit+1, fit+24
        for offset in range(1, 25):
            at = fit+offset
            concurrency = np.searchsorted(starts, at, side='right')-np.searchsorted(ends, at, side='left')
            require(np.all(concurrency >= 1), 'No coverage for own training window')
            raw += 1/concurrency/24
    else:
        require(variant == 'recent_half_life', 'Unexpected weighting variant')
        age_days = np.asarray((times[fit[-1]]-times[fit]).total_seconds())/86400.
        raw = np.exp(np.log(.5)*age_days/365.)
    weights = np.empty(len(fit), float)
    for side in (0, 1):
        selected = target == side
        weights[selected] = raw[selected] / raw[selected].sum() * len(fit)/2
    with np.load(directory/'weights.npz', allow_pickle=False) as saved:
        require(set(saved.files) == {'positions', 'targets', 'weights', 'raw_weights'}, 'Weight archive differs')
        np.testing.assert_array_equal(saved['positions'], fit); np.testing.assert_array_equal(saved['targets'], target)
        np.testing.assert_allclose(saved['raw_weights'], raw, rtol=1e-9, atol=1e-10)
        np.testing.assert_allclose(saved['weights'], weights, rtol=1e-9, atol=1e-10)
    subset_check(record, dict(variant=variant, rows=len(fit), class_weight_sums=[len(fit)/2, len(fit)/2],
        effective_sample_size=float(weights.sum()**2 / np.sum(weights**2)),
        raw_weight_range=[float(raw.min()), float(raw.max())]))
    models = dict(baseline_models)
    model = xgb.XGBClassifier(); model.load_model(directory/'stage2.json')
    require(model.get_booster().feature_names == list(relative) and model.get_booster().num_boosted_rounds() == 180,
            'Weighted model schema/rounds differ')
    models['stage2'] = model
    continuation = model.predict_proba(relative.iloc[cal])[:, 1]
    call = np.where(context.price_action_side.to_numpy()[cal] == 0, continuation, 1-continuation)
    mapping = independent_calibration(call, (labels[cal] == 0).astype(int), times[cal], 'stage2', refit_on_audit=False)
    subset_check(record['calibration'], mapping)
    mappings = dict(baseline_mappings); mappings['stage2'] = mapping
    return models, mappings


def audit_registry_row(row, result, *, include_stage1):
    a, f, o, s = result['actionable'], result['frequency'], result['opportunities'], result['stage1_native']
    expected = dict(events=a['signal_count'], calls=a['signal_counts']['CALL'], puts=a['signal_counts']['PUT'],
        sessions=f['observed_regular_sessions'], events_per_session=f['mean_events_per_session'],
        strict=a['strict_directional_precision'], resolved=a['resolved_directional_precision'],
        captured=o['captured'], opportunities=o['opportunity_count'], capture_rate=o['capture_rate'],
        stage2_auc=result['stage2_native']['roc_auc'])
    if include_stage1:
        expected.update(stage1_auc=s['roc_auc'], stage1_brier=s['brier_score'], stage1_log_loss=s['log_loss'],
                        stage1_balanced_accuracy=s['balanced_accuracy'])
    subset_check(row, expected)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--include-weights', action='store_true', help='Also audit all six completed Stage2 weighting experiments')
    args = parser.parse_args()
    print('Independent pre-2026 probability-study audit started.')
    hashes = evidence_files(args.include_weights)
    output = STUDY / ('independent_audit_with_weights.json' if args.include_weights else 'independent_audit.json')
    if output.exists():
        previous = read(output)
        require(previous['evidence_sha256'] == hashes, 'Completed audit evidence changed')
        require(previous['audit_source_sha256'] == digest(__file__), 'Auditor changed after completion')
        require(previous['verification_passed'] and all(previous['checks'].values()), 'Prior audit incomplete')
        print('Independent audit already complete; all evidence hashes unchanged.')
        return
    record = read(STUDY / 'protocol.json')
    check_hashes(ROOT, record['source_hashes'])
    for name, expected in record['versions'].items():
        require(version(name) == expected, f'Dependency changed: {name}')
    require(record['protocol']['years'] == list(YEARS) and record['protocol']['variants'] == list(VARIANTS), 'Study design changed')
    require(record['protocol']['data_cutoff_exclusive'] == '2026-01-01', 'Study cutoff changed')
    check_hashes(BASELINE, read(STUDY / 'provenance.json')['baseline_hashes'])
    cache = read(STUDY / 'development.json'); check_hashes(STUDY, cache['hashes'])
    require(cache['sources'] == read(BASELINE / 'inputs.json')['source_hashes'], 'Input-cache source lineage differs')
    require(pd.Timestamp(cache['last_timestamp']) < pd.Timestamp('2026-01-01', tz='Asia/Kolkata'), 'Cached evaluation data forbidden')
    completed = read(STUDY / 'study_complete.json')
    require(completed['status'] == 'complete' and completed['experiments'] == 9 and not completed['test_2026_used']
            and not completed['production_promoted'], 'Study completion differs')
    require(completed['experiment_registry_sha256'] == digest(STUDY / 'experiments.csv'), 'Registry changed')
    weighted_registry = None
    if args.include_weights:
        root = STUDY / 'stage2_weights'
        weighted_record = read(root/'protocol.json')
        check_hashes(ROOT, weighted_record['sources'])
        require(weighted_record['parent_protocol_sha256'] == digest(STUDY/'protocol.json'), 'Weighting parent protocol differs')
        require(weighted_record['protocol']['years'] == list(YEARS)
                and weighted_record['protocol']['variants'] == list(WEIGHT_VARIANTS)
                and weighted_record['protocol']['cutoff_exclusive'] == '2026-01-01'
                and weighted_record['protocol']['half_life_calendar_days'] == 365.
                and weighted_record['protocol']['uniqueness_horizon'] == 24, 'Weighting design differs')
        done = read(root/'study_complete.json')
        require(done['status'] == 'complete' and done['experiments'] == 6
                and not done['test_2026_used'] and not done['production_promoted'], 'Weighting completion differs')
        require(done['registry_sha256'] == digest(root/'experiments.csv'), 'Weighting registry changed')
        weighted_registry = pd.read_csv(root/'experiments.csv')
        require(len(weighted_registry) == 6 and not weighted_registry.duplicated(['year', 'variant']).any(), 'Weighting registry invalid')
    # Rebuild causal features and independently rebuild labels, option lag,
    # event triggers and setup-relative coordinates from frozen raw inputs.
    data = dataset_inputs(BASELINE / 'inputs')
    require(len(data[0]) == cache['rows'], 'Study input row count differs')
    verified = []
    registry = pd.read_csv(STUDY / 'experiments.csv')
    require(len(registry) == 9 and not registry.duplicated(['year', 'variant']).any(), 'Registry missing or duplicate experiments')
    with tqdm(total=15 if args.include_weights else 9, desc='Independent study replay', unit='experiment') as progress:
        for year in YEARS:
            models, mappings, parts, bounds = fold_models(data, year)
            previous_direction = None
            for variant in VARIANTS:
                directory = STUDY / f'fold_{year}' / variant
                frozen = read(directory / 'frozen_selection.json'); result = read(directory / 'results.json')
                table = pd.read_csv(directory / 'predictions.csv', float_precision='round_trip')
                require(result['year'] == year and result['variant'] == variant, 'Experiment identity differs')
                audit_selection(data, models, mappings, parts, bounds, variant, frozen)
                audit_result(data, models, mappings, parts['evaluation'], variant, frozen, result, table)
                if previous_direction is not None:
                    np.testing.assert_array_equal(previous_direction, table.call_score.to_numpy())
                previous_direction = table.call_score.to_numpy()
                row = registry.loc[(registry.year == year) & (registry.variant == variant)].iloc[0].to_dict()
                audit_registry_row(row, result, include_stage1=True)
                verified.append(dict(year=year, variant=variant, quality_acceptance={profile: result[profile+'_acceptance']
                    for profile in ('active_moves', 'setup_sniper')}))
                progress.update()
            if args.include_weights:
                baseline_table = pd.read_csv(STUDY/f'fold_{year}'/'baseline'/'predictions.csv', float_precision='round_trip')
                for variant in WEIGHT_VARIANTS:
                    weighted, maps = weighted_models(data, models, mappings, year, variant)
                    directory = STUDY/'stage2_weights'/f'fold_{year}'/variant
                    frozen = read(directory/'frozen_selection.json'); result = read(directory/'results.json')
                    table = pd.read_csv(directory/'predictions.csv', float_precision='round_trip')
                    require(result['year'] == year and result['variant'] == variant, 'Weighting experiment identity differs')
                    audit_selection(data, weighted, maps, parts, bounds, 'baseline', frozen)
                    audit_result(data, weighted, maps, parts['evaluation'], 'baseline', frozen, result, table)
                    np.testing.assert_array_equal(table.move_score.to_numpy(), baseline_table.move_score.to_numpy())
                    row = weighted_registry.loc[(weighted_registry.year == year) & (weighted_registry.variant == variant)].iloc[0].to_dict()
                    audit_registry_row(row, result, include_stage1=False)
                    verified.append(dict(year=year, variant=variant, quality_acceptance={profile: result[profile+'_acceptance']
                        for profile in ('active_moves', 'setup_sniper')}))
                    progress.update()
    require(hashes == evidence_files(args.include_weights), 'Evidence changed during audit')
    receipt = dict(verification_passed=True, checked_at_utc=datetime.now(timezone.utc).isoformat(),
        checks={name: True for name in ('complete_provenance_chain', 'baseline_preserved', 'bounded_pre2026_raw_inputs',
            'independent_labels_options_cusum_and_relative_features', 'purged_training_and_calibration_positions',
            'independent_q1_calibration_and_q2_audit', 'prior_only_policy_selection', 'loaded_model_prediction_replay',
            'closed_candle_prediction_timing', 'independent_classification_and_signal_metrics',
            'independent_frequency_opportunity_and_missed_gate_accounting', 'unchanged_acceptance',
            'shared_stage2_across_probability_variants', 'registry_consistency')},
        experiments=verified, evidence_sha256=hashes, audit_source_sha256=digest(__file__),
        production_promoted=False, deployment_eligible=False, test_2026_used=False,
        limitations=['Retrospective pre-2026 research, not an untouched holdout.',
            'Boosters are replayed and training memberships audited; costly booster fitting is not repeated.',
            'Causal feature regeneration uses the frozen production feature builder; downstream labels, events, calibration, policy and metrics have independent implementations.',
            'Calibration alone preserves ranking; different numerical cutoffs change the operating point.'])
    atomic_json(output, receipt)
    print('Independent study audit complete. Receipt saved to '+str(output))


if __name__ == '__main__':
    main()
