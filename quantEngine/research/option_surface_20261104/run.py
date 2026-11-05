"""Fixed-label Stage2 information test, isolated from production model discovery.

Reuse completed Stage1 folds. Compare existing continuation coordinates against
two option-IV level coordinates on exactly matched chronological populations.
"""
from copy import deepcopy
from importlib.metadata import version
from pathlib import Path
import csv

import numpy as np
import pandas as pd
import xgboost as xgb
from tqdm.auto import tqdm

from entry_ai.artifacts import ROOT, digest
from entry_ai.decision.classification_policy import ConfidencePolicy
from entry_ai.evaluation.classification import acceptance
from entry_ai.raw_events.common import atomic_json, check_hashes, read
from entry_ai.raw_events.models import STAGE2_PARAMS, calibrate, fit_binary
from entry_ai.raw_events.reporting import evaluate
from research.directional_recovery_20261029.run import (
    STUDY as PARENT, input_data, fold_scores, choose_policy, verify_predictions,
)
from entry_ai.raw_events.core import periods
from .context import LEVEL_FEATURES, extract_context, align_surface_context

STUDY = Path(__file__).resolve().parent
VARIANTS = ('matched_core', 'surface_lag1', 'surface_lag3')
PROTOCOL = dict(
    version='option_iv_information_v1', seed=42, years=[2023, 2024, 2025],
    variants=list(VARIANTS), cutoff_exclusive='2026-01-01',
    primary_comparison='surface_lag1 versus matched_core; lag3 is publication-delay sensitivity, not another selectable winner',
    population='Intersection of original native events and both lag1/lag3 complete IV contexts; same training/calibration/selection/evaluation masks for all variants',
    changed='Only Stage2 input columns: append 2 IV level coordinates oriented relative to causal event side',
    availability_decision='Before fitting, rejected 5min unchanged-contract delta: matched native retention only 66-79% in evaluation years versus 99%+ for levels. This decision used no outcomes; see native_retention.json.',
    fixed='Stage1 booster and mapping, primary labels, CUSUM, Stage2 balanced weights and parameters, Q1 calibration/Q2 audit, eight policies, selection rank, cooldown and acceptance',
    chronology='For Y: fit through Y-2, Q1 Y-1 calibration, Q2 audit, H2 policy, frozen evaluation in Y; 30min purge',
    promotion='Require positive Stage2 AUC and strict-precision deltas in every window, positive pooled paired-week strict interval, non-decreased pooled opportunity capture and signal count, and directional coverage at least baseline. Lag3 must retain positive pooled AUC and precision deltas. Unchanged deployment gates still required; no retrospective result proves future readiness.',
    stop='One fixed information group, no outcome-driven feature/threshold/parameter search',
    holdout='No 2026 data; all evaluations retrospective development, not an untouched future holdout',
)


def matched_data(base, aligned1, aligned3, variant):
    if variant not in VARIANTS:
        raise ValueError('Unknown information variant')
    frame, sessions, regular, labels, large, original, relative, columns, native = base
    for aligned in (aligned1, aligned3):
        if not aligned.index.equals(frame.index):
            raise ValueError('Surface data must match the full observable timeline')
    available = (aligned1.option_surface_available.to_numpy(bool)
                 & aligned3.option_surface_available.to_numpy(bool))
    for aligned in (aligned1, aligned3):
        available &= np.isfinite(aligned[LEVEL_FEATURES].to_numpy(float)).all(axis=1)
    matched = native & available
    context = original.copy(deep=False)
    context['research_options_available'] = original.research_options_available.to_numpy(bool) & available
    context.loc[~matched, 'price_action_side'] = 2
    coordinates = relative.copy(deep=False)
    columns = list(columns)
    if variant != 'matched_core':
        aligned = aligned1 if variant == 'surface_lag1' else aligned3
        side = original.price_action_side.to_numpy()
        sign = np.select([side == 0, side == 1], [1., -1.], default=0.)
        for source in LEVEL_FEATURES:
            name = 'relative_' + source
            coordinates[name] = sign * aligned[source].to_numpy(float)
            columns.append(name)
    return frame, sessions, regular, labels, large, context, coordinates, columns, matched


def load_parent(data, year):
    """Fail rather than accidentally repeat previous fitting."""
    directory = PARENT / f'fold_{year}'
    info = read(directory / 'fit.json')
    check_hashes(directory, info['hashes'])
    models = []
    for name in ('stage1_balanced', 'stage1_natural', 'stage2'):
        model = xgb.XGBClassifier()
        model.load_model(directory / f'{name}.json')
        models.append(model)
    parts, bounds = periods(data[0], data[2], year)
    return (*models, info, parts, bounds)


def train(data, parent, year, variant):
    frame, _, _, labels, large, context, coordinates, columns, native = data
    directory = STUDY / f'fold_{year}' / variant
    directory.mkdir(parents=True, exist_ok=True)
    valid = native & (labels >= 0) & (large >= 0)
    fit = parent[-2]['fit']; fit = fit[valid[fit] & (labels[fit] != 2)]
    cal = parent[-2]['cal']; cal = cal[valid[cal] & (labels[cal] != 2)]
    path = directory / 'fit.json'
    target = (labels[fit] == context.price_action_side.to_numpy()[fit]).astype(int)
    if path.exists():
        record = read(path); check_hashes(directory, record['hashes'])
        positions = np.load(directory / 'positions.npz')
        np.testing.assert_array_equal(positions['fit2'], fit)
        np.testing.assert_array_equal(positions['cal2'], cal)
        np.testing.assert_array_equal(positions['target'], target)
        if record['direction_features'] != columns:
            raise ValueError('Feature contract changed')
        model = xgb.XGBClassifier(); model.load_model(directory / 'stage2.json')
    else:
        model, fitted = fit_binary(coordinates.iloc[fit][columns], target, STAGE2_PARAMS)
        cont = model.predict_proba(coordinates.iloc[cal][columns])[:, 1]
        call = np.where(context.price_action_side.to_numpy()[cal] == 0, cont, 1-cont)
        mapping = calibrate(call, (labels[cal] == 0).astype(int), frame.timestamp.iloc[cal], 'stage2', refit_on_audit=False)
        model.save_model(directory / 'stage2.json')
        np.savez_compressed(directory / 'positions.npz', fit2=fit, cal2=cal, target=target)
        record = dict(variant=variant, direction_features=columns, fitted=fitted, calibration=mapping,
                      parent_fit_sha256=digest(PARENT / f'fold_{year}' / 'fit.json'),
                      protocol_sha256=digest(STUDY / 'protocol.json'),
                      fit_start=frame.timestamp.iloc[fit[0]], fit_end=frame.timestamp.iloc[fit[-1]],
                      hashes={n:digest(directory/n) for n in ('stage2.json', 'positions.npz')})
        atomic_json(path, record)
    info = deepcopy(parent[3]); info['calibration']['stage2'] = record['calibration']
    return (parent[0], parent[1], model, info, *parent[-2:]), directory


def run_variant(data, parent, year, variant):
    directory = STUDY / f'fold_{year}' / variant
    if (directory / 'complete.json').exists():
        check_hashes(directory, read(directory / 'complete.json')['hashes'])
        return read(directory / 'results.json')
    models, directory = train(data, parent, year, variant)
    frame, sessions, _, labels, _, context, _, _, native = data
    frozen_path = directory / 'frozen_selection.json'
    if not frozen_path.exists():
        atomic_json(frozen_path, choose_policy(data, models, 'baseline'))
    frozen = read(frozen_path)
    positions = models[-2]['evaluation']
    move, call = fold_scores(data, models, positions, 'baseline')
    metrics, table, _ = evaluate(frame, sessions, positions, labels, move, call,
        ConfidencePolicy(**frozen['policy']), context.iloc[positions],
        exposure_positions=positions, native_mask=native[positions])
    checks = verify_predictions(data, positions, table, metrics, frozen['policy'], move, call)
    metrics.update(year=year, variant=variant, deployment_eligible=False)
    for profile in ('active_moves', 'setup_sniper'):
        metrics[profile+'_acceptance'] = acceptance(metrics['actionable'], metrics['stage1_native'], profile)
    table['as_of'] = pd.to_datetime(table.timestamp, utc=True) + pd.Timedelta(minutes=1)
    table.to_csv(directory/'predictions.csv', index=False, float_format='%.17g')
    atomic_json(directory/'results.json', metrics)
    atomic_json(directory/'verification.json', dict(verification_passed=all(checks.values()), checks=checks,
                scope='Independent research policy/metrics checks; full saved-score and source audit still required'))
    files = ('stage2.json', 'positions.npz', 'fit.json', 'frozen_selection.json', 'predictions.csv', 'results.json', 'verification.json')
    atomic_json(directory/'complete.json', dict(status='complete', hashes={n:digest(directory/n) for n in files}))
    return metrics


def main():
    print('Option-IV information investigation started.')
    snapshots, metadata = extract_context(STUDY)
    sources = [Path(__file__), STUDY/'context.py', STUDY/'availability_audit.py',
               STUDY/'retention_audit.py', PARENT/'run.py']
    record = dict(protocol=PROTOCOL, sources={str(p.relative_to(ROOT)):digest(p) for p in sources},
        parent_protocol_sha256=digest(PARENT/'protocol.json'),
        parent_data_sha256=digest(PARENT/'development.joblib'),
        surface_metadata=metadata, retention_audit_sha256=digest(STUDY/'native_retention.json'),
        versions={n:version(n) for n in ('numpy','pandas','xgboost','scikit-learn','joblib')})
    if (STUDY/'protocol.json').exists():
        if read(STUDY/'protocol.json') != record:
            raise ValueError('Study source, data or protocol changed; preserve results in a separate study')
    else:
        atomic_json(STUDY/'protocol.json', record)
    base = input_data()
    aligned1 = align_surface_context(base[0], snapshots, lag_minutes=1, include_change=False)
    aligned3 = align_surface_context(base[0], snapshots, lag_minutes=3, include_change=False)
    rows = []
    with tqdm(total=9, desc='Matched option-IV comparisons', unit='experiment') as bar:
        for year in PROTOCOL['years']:
            parent = load_parent(base, year)
            for variant in VARIANTS:
                data = matched_data(base, aligned1, aligned3, variant)
                r = run_variant(data, parent, year, variant)
                a, f, o = r['actionable'], r['frequency'], r['opportunities']
                rows.append(dict(year=year, variant=variant, events=a['signal_count'],
                    calls=a['signal_counts']['CALL'], puts=a['signal_counts']['PUT'],
                    sessions=f['observed_regular_sessions'], events_per_session=f['mean_events_per_session'],
                    strict=a['strict_directional_precision'], resolved=a['resolved_directional_precision'],
                    captured=o['captured'], opportunities=o['opportunity_count'], capture_rate=o['capture_rate'],
                    stage2_auc=r['stage2_native']['roc_auc'], artifact_path=str(STUDY/f'fold_{year}'/variant),
                    status='research_complete_pending_full_audit'))
                with (STUDY/'experiments.csv').open('w', newline='', encoding='utf-8') as stream:
                    writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
                    writer.writeheader(); writer.writerows(rows)
                bar.update()
    atomic_json(STUDY/'study_complete.json', dict(status='complete', experiments=9,
        registry_sha256=digest(STUDY/'experiments.csv'), production_promoted=False, test_2026_used=False))
    print('Option-IV information investigation complete. Results saved under '+str(STUDY))


if __name__ == '__main__':
    main()
