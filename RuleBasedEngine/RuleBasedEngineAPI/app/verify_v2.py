"""Read-only A5 equivalence check against an independently audited saved study.

Does not rerun selection, alter the study, or claim new out-of-sample evidence.
"""
import argparse
import ast
import csv
import gzip
import hashlib
import json
from math import isclose
from pathlib import Path

import pandas as pd

from .db import make_engine
from .engine import generate, score
from .market import Market, bounds
from .schemas import Rules


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify(study, phase):
    study = Path(study)
    protocol = json.loads((study / 'protocol.json').read_text())
    audit = json.loads((study / 'verification.json').read_text())
    assert audit['passed'], 'Original study audit did not pass'
    assert digest(study / 'protocol.json') == audit['protocol_sha256']
    assert digest(study / 'frozen_selection.json') == audit['frozen_selection_sha256']
    reference = study / f'{phase}_A5.csv.gz'
    receipt = next(r for r in audit['files'] if r['phase'] == phase and r['experiment'] == 'A5')
    assert digest(reference) == receipt['csv_sha256'], 'Reference predictions changed'
    # Legacy fields never affected A5. They are deliberately absent in production.
    config = Rules.model_validate({k: v for k, v in protocol['configurations']['A5'].items()
                                   if k in Rules.model_fields})
    start, end = bounds(*protocol['periods'][phase])
    engine = make_engine()
    try:
        raw = Market(engine).load(start, end, config)
    finally:
        engine.dispose()
    generated, _ = generate(raw, config, start, end, observed_at=end)
    actual = score(generated, raw, observed_at=end)
    with gzip.open(reference, 'rt', encoding='utf-8', newline='') as stream:
        expected = list(csv.DictReader(stream))
    assert len(actual) == len(expected), 'Decision count changed'
    checks = 0
    for current, saved in zip(actual, expected):
        for key, text in saved.items():
            value = current.get(key)
            context = (current['as_of'], key, value, text)
            if value is None:
                assert text == '', context
            elif isinstance(value, list):
                assert value == ast.literal_eval(text), context
            elif isinstance(value, bool):
                assert text == str(value), context
            elif isinstance(value, (int, float)):
                assert isclose(value, float(text), rel_tol=1e-12, abs_tol=1e-8), context
            elif key in ('timestamp', 'as_of', 'target_timestamp', 'higher_as_of'):
                assert pd.Timestamp(value) == pd.Timestamp(text), context
            else:
                assert str(value) == text, context
            checks += 1
    emitted = [r for r in actual if r['signal'] != 'NO TRADE']
    # Independently check exact future-minute outcomes and non-overlap as well.
    minute_prices = dict(zip(pd.to_datetime(raw.timestamp, utc=True), raw.close))
    active_until = None
    for row in emitted:
        at = pd.Timestamp(row['as_of'])
        target = pd.Timestamp(row['target_timestamp'])
        assert target == at + pd.Timedelta(minutes=config.prediction_horizon_minutes)
        if not config.allow_overlapping_predictions and active_until is not None:
            assert at >= active_until, 'Overlapping emitted predictions'
        active_until = target
        if row['outcome'] in ('correct', 'incorrect'):
            price = minute_prices[target - pd.Timedelta(minutes=1)]
            assert row['future_price'] == price
            correct = price > row['price'] if row['signal'] == 'CALL' else price < row['price']
            assert (row['outcome'] == 'correct') == correct
    correct = sum(r['outcome'] == 'correct' for r in emitted)
    assert correct == receipt['correct']
    assert sum(r['outcome'] in ('correct', 'incorrect') for r in emitted) == receipt['evaluated']
    return {'passed': True, 'phase': phase, 'decision_count': len(actual),
            'field_checks': checks, 'signal_count': len(emitted), 'correct': correct,
            'reference_sha256': digest(reference), 'configuration': config.model_dump(),
            'production_source_sha256': {p.name: digest(p) for p in Path(__file__).parent.glob('*.py')},
            'scope': 'A5 cleanup equivalence only; historical data, not a fresh performance test.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('study', type=Path)
    parser.add_argument('--phase', choices=['development', 'validation', 'final'], default='final')
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    if args.output.exists():
        parser.error('Output exists; choose a new receipt path')
    result = verify(args.study, args.phase)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open('x', encoding='utf-8') as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
    print(f"A5 verification passed: {result['decision_count']} decisions, {result['signal_count']} signals.")


if __name__ == '__main__':
    main()
