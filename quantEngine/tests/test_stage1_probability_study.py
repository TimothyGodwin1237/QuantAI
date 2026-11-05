import numpy as np
import pandas as pd
import pytest

from research.directional_recovery_20261029.run import natural_calibration
from entry_ai.raw_events.independent_metrics import independent_mapping


def sample(year=2024):
    rng = np.random.default_rng(41)
    scores = rng.uniform(.04, .9, 3000)
    targets = (rng.uniform(size=3000) < .82 + .17*scores).astype(int)
    times = pd.date_range(f'{year}-01-10', periods=1500, freq='min', tz='Asia/Kolkata').append(
        pd.date_range(f'{year}-04-10', periods=1500, freq='min', tz='Asia/Kolkata'))
    return scores, targets, times


def test_natural_probabilities_are_audited_without_an_arbitrary_class_cutoff():
    scores, targets, times = sample()
    mapping = natural_calibration(scores, targets, times)
    assert mapping['method'] == 'sigmoid'
    assert mapping['mapped_brier'] < mapping['raw_brier']
    assert mapping['mapped_log_loss'] < mapping['raw_log_loss']
    assert mapping['refit_on_audit'] is False
    mapped = independent_mapping(scores, mapping)
    assert np.all(np.diff(mapped[np.argsort(scores)]) >= 0)
    assert mapped.mean() > scores.mean()


def test_audit_targets_never_change_fitted_mapping_parameters():
    scores, targets, times = sample()
    first = natural_calibration(scores, targets, times)
    targets[1500:] = 1-targets[1500:]
    second = natural_calibration(scores, targets, times)
    assert first['audited_slope'] == second['audited_slope']
    assert first['audited_intercept'] == second['audited_intercept']
    assert second['method'] == 'identity'


def test_purged_boundary_rows_do_not_fit_mapping():
    scores, targets, times = sample()
    extra_time = pd.Timestamp('2024-03-31T23:45:00+05:30')
    idx = times.searchsorted(extra_time)
    augmented = times.insert(idx, extra_time)
    a = natural_calibration(np.insert(scores, idx, .001), np.insert(targets, idx, 1), augmented)
    b = natural_calibration(scores, targets, times)
    assert a['audited_slope'] == b['audited_slope']
    assert a['audited_intercept'] == b['audited_intercept']


@pytest.mark.parametrize('kind', ['2026', 'out_of_order', 'nonfinite', 'invalid_target', 'horizon_overlap'])
def test_rejects_invalid_or_future_calibration(kind):
    scores, targets, times = sample(2026 if kind == '2026' else 2024)
    if kind == 'out_of_order': times = times[::-1]
    if kind == 'nonfinite': scores[0] = np.nan
    if kind == 'invalid_target': targets[0] = 2
    if kind == 'horizon_overlap': times = times[:-1].append(pd.DatetimeIndex(['2024-06-30T23:45:00+05:30']))
    with pytest.raises(ValueError): natural_calibration(scores, targets, times)
