"""Independent replay audit for the fixed two-coordinate IV information study.

No trainer, surface constructor, selector or production reporter is imported.
Reuse the older independent audit's chronological model and metric primitives;
reconstruct the new surface validity/alignment/matched population separately.
This checks fitted-model evidence, not historical provider publication latency.
"""
from datetime import datetime, timezone
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
import json

import joblib
import numpy as np
import pandas as pd
import xgboost as xgb
from tqdm.auto import tqdm

from entry_ai.artifacts import ROOT, digest
from entry_ai.raw_events.common import atomic_json, check_hashes, read
from entry_ai.raw_events.independent import independent_calibration, subset_check
from entry_ai.raw_events.workflow_verify import dataset_inputs
from research.directional_recovery_20261029 import audit as parent_audit

STUDY = Path(__file__).resolve().parent
PARENT = STUDY.parent / 'directional_recovery_20261029'
BASELINE = parent_audit.BASELINE
YEARS = (2023, 2024, 2025)
VARIANTS = ('matched_core', 'surface_lag1', 'surface_lag3')
FEATURES = ('surface_atm_iv_spread', 'surface_otm_iv_skew')
START = pd.Timestamp('2020-01-01', tz='Asia/Kolkata')
STOP = pd.Timestamp('2026-01-01', tz='Asia/Kolkata')
require = parent_audit.require


def evidence_files():
    paths = [STUDY/name for name in ('protocol.json', 'surface_snapshots.json',
        'surface_snapshots.joblib', 'experiments.csv', 'study_complete.json',
        'run.py', 'context.py', 'availability_audit.py', 'availability.json',
        'retention_audit.py', 'native_retention.json', 'context_validation.json')]
    paths += [PARENT/name for name in ('protocol.json', 'provenance.json',
        'development.json', 'development.joblib', 'audit.py')]
    record = read(STUDY/'protocol.json')
    paths += [ROOT/name for name in record['sources']]
    paths += [ROOT/name for name in read(PARENT/'protocol.json')['source_hashes']]
    provenance = read(PARENT/'provenance.json')
    paths += [BASELINE/name for name in provenance['baseline_hashes']]
    for year in YEARS:
        directory = PARENT/f'fold_{year}'
        parent = read(directory/'fit.json')
        check_hashes(directory, parent['hashes'])
        paths += [directory/'fit.json', *[directory/name for name in parent['hashes']]]
        for variant in VARIANTS:
            child = STUDY/f'fold_{year}'/variant
            marker = child/'complete.json'
            require(marker.is_file(), f'Incomplete comparison: {child}')
            completed = read(marker)
            require(completed['status'] == 'complete', f'Invalid completion marker: {child}')
            check_hashes(child, completed['hashes'])
            paths += [marker, *[child/name for name in completed['hashes']]]
    require(all(p.is_file() for p in paths), 'Missing evidence file')
    return {str(p.relative_to(ROOT)): digest(p) for p in sorted(set(paths))}


def independent_surface(snapshots):
    """Rebuild the two used level features without trusting saved validity flags."""
    required = ['timestamp', 'expiry_date', 'selected_rows', 'call_rows', 'put_rows',
        'strike_count', 'paired_strikes', 'valid_rows', 'spot_min', 'spot_max',
        'volume', 'oi', 'atm_strike', 'atm_call_iv', 'atm_put_iv',
        'otm_call_count', 'otm_put_count', 'otm_call_valid', 'otm_put_valid',
        'otm_call_iv', 'otm_put_iv', 'regular_grid', 'strike_grid', 'valid_level',
        *FEATURES]
    require(set(required).issubset(snapshots.columns), 'Missing surface schema columns')
    times = pd.DatetimeIndex(pd.to_datetime(snapshots.timestamp, utc=True)).as_unit('ns')
    require(len(times) and not times.hasnans and times.is_unique and times.is_monotonic_increasing,
            'Source snapshots must be ordered, unique and complete')
    require(times.min() >= START and times.max() < STOP, 'Surface source cutoff violated')
    numeric = required[2:21]
    values = snapshots[numeric].apply(pd.to_numeric, errors='coerce').to_numpy(float)
    valid = np.isfinite(values).all(axis=1)
    for field, count in (('selected_rows',22), ('call_rows',11), ('put_rows',11),
        ('strike_count',11), ('paired_strikes',11), ('valid_rows',22),
        ('otm_call_count',3), ('otm_put_count',3), ('otm_call_valid',3), ('otm_put_valid',3)):
        valid &= snapshots[field].to_numpy(float) == count
    valid &= snapshots.regular_grid.eq(True).to_numpy() & snapshots.strike_grid.notna().to_numpy()
    valid &= (snapshots.spot_min.to_numpy(float) > 0)
    valid &= (snapshots.spot_max.to_numpy(float) - snapshots.spot_min.to_numpy(float) <= .05)
    valid &= (snapshots.volume.to_numpy(float) > 0) & (snapshots.oi.to_numpy(float) > 0)
    for field in ('atm_call_iv', 'atm_put_iv'):
        raw = snapshots[field].to_numpy(float)
        valid &= (raw > 0) & (raw <= 300.)
    local = times.tz_convert('Asia/Kolkata')
    expires = pd.to_datetime(snapshots.expiry_date, errors='coerce')
    valid &= expires.notna().to_numpy() & (expires.to_numpy() >= pd.to_datetime(local.date).to_numpy())
    minute = local.hour*60 + local.minute
    valid &= (minute >= 555) & (minute < 930) & (local.second == 0) & (local.microsecond == 0) & (local.nanosecond == 0)
    coordinates = np.full((len(snapshots), 2), np.nan)
    for column, (call_name, put_name) in enumerate((('atm_call_iv','atm_put_iv'), ('otm_call_iv','otm_put_iv'))):
        call = snapshots[call_name].to_numpy(float)
        put = snapshots[put_name].to_numpy(float)
        coordinates[valid,column] = (call[valid]-put[valid])/(call[valid]+put[valid])
    np.testing.assert_array_equal(snapshots.valid_level.to_numpy(bool), valid)
    np.testing.assert_allclose(snapshots[list(FEATURES)].to_numpy(float), coordinates,
                               rtol=1e-12, atol=1e-12, equal_nan=True)
    return times, valid, coordinates


def independent_align(times, surface, lag):
    """Last observed snapshot, including invalid rows, with exact lag/age limits."""
    require(lag in (1,3), 'Unregistered lag')
    target = pd.DatetimeIndex(times).as_unit('ns')
    require(not target.hasnans and target.is_unique and target.is_monotonic_increasing,
            'Target timestamps must be unique, chronological and complete')
    require(not len(target) or (target.min() >= START and target.max() < STOP),
            'Target timestamp cutoff violated')
    source, source_valid, coordinates = surface
    minute_ns = 60*1_000_000_000
    lookup = target.asi8-lag*minute_ns
    index = np.searchsorted(source.asi8, lookup, side='right')-1
    safe = np.maximum(index, 0)
    local = target.tz_convert('Asia/Kolkata')
    valid = (index >= 0) & (lookup-source.asi8[safe] <= minute_ns) & source_valid[safe]
    valid &= local.date == source[safe].tz_convert('Asia/Kolkata').date
    minute = local.hour*60+local.minute
    valid &= (minute >= 555) & (minute < 930) & (local.second == 0) & (local.microsecond == 0) & (local.nanosecond == 0)
    output = coordinates[safe].copy()
    output[~valid] = np.nan
    require(np.all(source.asi8[safe[valid]] <= target.asi8[valid]-lag*minute_ns), 'Surface future access')
    return output, valid


def matched_data(base, lag1, lag3, variant):
    frame, sessions, times, dates, regular, labels, large, raw, context0, relative0, native0, population0 = base
    require(variant in VARIANTS, 'Unknown comparison')
    available = lag1[1] & lag3[1] & np.isfinite(lag1[0]).all(axis=1) & np.isfinite(lag3[0]).all(axis=1)
    native = native0 & available
    side = context0.price_action_side.to_numpy(int)
    context = context0.copy(deep=False)
    context['price_action_side'] = np.where(native, side, 2)
    relative = relative0.copy(deep=False)
    if variant != 'matched_core':
        values = lag1[0] if variant == 'surface_lag1' else lag3[0]
        sign = np.where(side == 0, 1., np.where(side == 1, -1., 0.))
        for column, name in enumerate(FEATURES):
            relative['relative_'+name] = sign*values[:,column]
    population = dict(population0)
    population['options_available'] = population0['options_available'] & available
    return frame,sessions,times,dates,regular,labels,large,raw,context,relative,native,population


def child_models(data, parent_models, parent_maps, parts, bounds, year, variant):
    frame, _, times, _, _, labels, large, _, context, relative, native, _ = data
    directory = STUDY/f'fold_{year}'/variant
    record = read(directory/'fit.json')
    check_hashes(directory, record['hashes'])
    eligible = native & (labels >= 0) & (large >= 0) & (labels != 2)
    expected = {}
    for phase in ('fit','cal'):
        p = parts[phase]
        expected[phase+'2'] = p[eligible[p] & (times[p]+pd.Timedelta(minutes=30) < bounds[phase][1])]
    fit, cal = expected['fit2'], expected['cal2']
    side = context.price_action_side.to_numpy(int)
    target = (labels[fit] == side[fit]).astype(int)
    with np.load(directory/'positions.npz', allow_pickle=False) as archive:
        require(set(archive.files) == {'fit2','cal2','target'}, 'Unexpected fitted groups')
        for key, value in {**expected, 'target':target}.items():
            np.testing.assert_array_equal(archive[key], value, err_msg=key)
    counts = np.bincount(target, minlength=2)
    require(np.all(counts > 0), 'Missing Stage2 class')
    parent = read(PARENT/f'fold_{year}'/'fit.json')
    subset_check(record, dict(variant=variant, direction_features=list(relative),
        fitted=dict(rows=len(fit), class_counts=counts.tolist(), class_weights=(len(fit)/(2*counts)).tolist(),
                    parameters=parent['stage2']['parameters']),
        fit_start=times[fit[0]].isoformat(), fit_end=times[fit[-1]].isoformat(),
        parent_fit_sha256=digest(PARENT/f'fold_{year}'/'fit.json'), protocol_sha256=digest(STUDY/'protocol.json')))
    model = xgb.XGBClassifier(); model.load_model(directory/'stage2.json')
    booster = model.get_booster()
    require(booster.feature_names == list(relative), 'Fitted feature contract differs')
    require(booster.num_boosted_rounds() == 180, 'Stage2 rounds changed')
    require(json.loads(booster.save_config())['learner']['objective']['name'] == 'binary:logistic', 'Stage2 objective changed')
    continuation = model.predict_proba(relative.iloc[cal])[:,1]
    call = np.where(side[cal] == 0, continuation, 1-continuation)
    mapping = independent_calibration(call, (labels[cal] == 0).astype(int), times[cal], 'stage2', refit_on_audit=False)
    subset_check(record['calibration'], mapping)
    models, maps = dict(parent_models), dict(parent_maps)
    models['stage2'] = model; maps['stage2'] = mapping
    return models, maps


def main():
    print('Independent option-IV comparison verification started.')
    hashes = evidence_files()
    output = STUDY/'independent_verification.json'
    if output.exists():
        previous = read(output)
        require(previous['evidence_sha256'] == hashes and previous['audit_source_sha256'] == digest(__file__),
                'Completed verification evidence or auditor changed')
        require(previous['verification_passed'] and all(previous['checks'].values()), 'Incomplete prior verification')
        print('Independent verification already complete; evidence hashes unchanged.')
        return
    record = read(STUDY/'protocol.json')
    check_hashes(ROOT, record['sources'])
    check_hashes(ROOT, read(PARENT/'protocol.json')['source_hashes'])
    check_hashes(BASELINE, read(PARENT/'provenance.json')['baseline_hashes'])
    require(record['parent_protocol_sha256'] == digest(PARENT/'protocol.json'), 'Parent protocol changed')
    require(record['parent_data_sha256'] == digest(PARENT/'development.joblib'), 'Parent data changed')
    design = record['protocol']
    require(design['version'] == 'option_iv_information_v1' and design['seed'] == 42
            and design['years'] == list(YEARS) and design['variants'] == list(VARIANTS)
            and design['cutoff_exclusive'] == '2026-01-01', 'Study protocol differs')
    for name, expected in record['versions'].items():
        require(version(name) == expected, 'Dependency version changed: '+name)
    meta = read(STUDY/'surface_snapshots.json')
    require(record['surface_metadata'] == meta, 'Surface metadata changed after protocol freeze')
    require(meta['cache_sha256'] == digest(STUDY/'surface_snapshots.joblib')
            and meta['query_sha256'] == sha256(meta['query'].encode()).hexdigest(), 'Snapshot/query digest differs')
    require("timestamp >= TIMESTAMPTZ '2020-01-01 00:00:00+05:30'" in meta['query']
            and "timestamp < TIMESTAMPTZ '2026-01-01 00:00:00+05:30'" in meta['query'], 'Source SQL cutoff absent')
    require(meta['features'][:2] == list(FEATURES) and meta['iv_ceiling_percent'] == 300., 'Surface definition changed')
    done = read(STUDY/'study_complete.json')
    require(done['status'] == 'complete' and done['experiments'] == 9 and not done['production_promoted']
            and not done['test_2026_used'] and done['registry_sha256'] == digest(STUDY/'experiments.csv'), 'Completion/registry differs')
    registry = pd.read_csv(STUDY/'experiments.csv')
    require(len(registry) == 9 and not registry.duplicated(['year','variant']).any(), 'Registry comparison count differs')
    snapshots = joblib.load(STUDY/'surface_snapshots.joblib')
    surface = independent_surface(snapshots)
    require(meta['rows'] == len(snapshots) and meta['valid_levels'] == int(surface[1].sum()), 'Snapshot metadata counts differ')
    del snapshots
    base = dataset_inputs(BASELINE/'inputs')
    require(len(base[0]) == read(PARENT/'development.json')['rows'], 'Underlying data row count differs')
    lag1, lag3 = independent_align(base[2], surface, 1), independent_align(base[2], surface, 3)
    del surface
    verified = []
    with tqdm(total=9, desc='Independent IV comparison replay', unit='comparison') as bar:
        for year in YEARS:
            parent_models, parent_maps, parts, bounds = parent_audit.fold_models(base, year)
            reference_move = None
            for variant in VARIANTS:
                data = matched_data(base, lag1, lag3, variant)
                models, mappings = child_models(data, parent_models, parent_maps, parts, bounds, year, variant)
                directory = STUDY/f'fold_{year}'/variant
                frozen, result = read(directory/'frozen_selection.json'), read(directory/'results.json')
                table = pd.read_csv(directory/'predictions.csv', float_precision='round_trip')
                require(result['year'] == year and result['variant'] == variant, 'Result identity differs')
                parent_audit.audit_selection(data, models, mappings, parts, bounds, 'baseline', frozen)
                parent_audit.audit_result(data, models, mappings, parts['evaluation'], 'baseline', frozen, result, table)
                if reference_move is not None:
                    np.testing.assert_array_equal(reference_move, table.move_score.to_numpy())
                reference_move = table.move_score.to_numpy()
                row = registry.loc[(registry.year == year)&(registry.variant == variant)].iloc[0].to_dict()
                parent_audit.audit_registry_row(row, result, include_stage1=False)
                verified.append(dict(year=year, variant=variant, quality_acceptance={profile:result[profile+'_acceptance']
                    for profile in ('active_moves','setup_sniper')}))
                bar.update()
    require(hashes == evidence_files(), 'Evidence changed during verification')
    atomic_json(output, dict(verification_passed=True, checked_at_utc=datetime.now(timezone.utc).isoformat(),
        checks={name:True for name in ('complete_provenance_chain','baseline_preserved','bounded_pre2026_inputs',
            'independent_surface_level_formula_and_validity','independent_closed_candle_lag_and_missingness',
            'matched_population_across_all_variants','independent_labels_events_and_relative_features',
            'purged_training_memberships_and_exact_class_balance','q1_calibration_and_q2_audit',
            'independent_prior_only_eight_policy_selection','loaded_model_full_timeline_score_replay',
            'closed_candle_prediction_timing','independent_classification_frequency_and_opportunity_metrics',
            'unchanged_acceptance','identical_stage1_predictions','registry_consistency')},
        experiments=verified, evidence_sha256=hashes, audit_source_sha256=digest(__file__),
        production_promoted=False, deployment_eligible=False, test_2026_used=False,
        limitations=['All periods are retrospective development; no untouched future confirmation.',
            'Checks immutable aggregated option snapshot arithmetic and provenance; does not independently refetch every raw contract row.',
            'Historical IV publication latency and provider methodology are not independently observed.',
            'Booster fitting is not repeated; fitted-model replay, declared parameters and exact training memberships/class weights are audited.',
            'Frozen production feature builder regenerates base candles; labels, events, IV alignment, calibration, policy and metrics have independent audit implementations.']))
    print('Independent option-IV verification complete. Receipt saved to '+str(output))


if __name__ == '__main__':
    main()
