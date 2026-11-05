"""Reproducible parity/performance check against the preserved batch runtime.

Uses immutable <=2025 saved market inputs; never trains or selects a policy.
Reports are separate from the saved model. No previous result is overwritten.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys
from time import perf_counter
from unittest.mock import patch

import joblib
import numpy as np
import pandas as pd
from tqdm.auto import tqdm

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from entry_ai.raw_events.runtime import DevelopmentPipeline as Reference
from entry_ai.raw_events.streaming_runtime import DevelopmentPipeline as Streaming
from entry_ai.raw_events.workflow_data import stamp
from entry_ai.raw_events.common import read, atomic_json
from entry_ai.artifacts import digest, ROOT


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('model', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--start', default='2025-07-01')
    parser.add_argument('--stop', default='2025-08-01')
    parser.add_argument('--reference-batch', type=int, default=128)
    parser.add_argument('--stream-batch', type=int, default=1024)
    args = parser.parse_args()
    if args.output.exists():
        raise ValueError('Use a unique report path; completed evidence is immutable')
    args.output.parent.mkdir(parents=True, exist_ok=True)
    start, stop = stamp(args.start), stamp(args.stop)
    if not stamp('2020-01-01') <= start < stop <= stamp('2026-01-01'):
        raise ValueError('Benchmark is restricted to pre-2026 inputs')
    print('Runtime parity benchmark started...')
    model = args.model.resolve()
    dataset = read(model/'inputs/dataset.json')
    if digest(model/'inputs/market.joblib') != dataset['files']['market.joblib']:
        raise ValueError('Saved market inputs changed')
    packet = joblib.load(model/'inputs/market.joblib')
    candles, snapshots = packet['candles'], packet['options']
    columns = ['timestamp', 'open', 'high', 'low', 'close', 'volume', 'symbol', 'interval', 'is_muhurat']
    candles = candles[columns].copy()
    times = pd.DatetimeIndex(pd.to_datetime(candles.timestamp, utc=True))
    valid = (times.as_unit('ns').asi8 % 60_000_000_000 == 0) & ~candles.is_muhurat.fillna(False).to_numpy(bool)
    candles = candles.loc[valid].drop_duplicates('timestamp').reset_index(drop=True)
    days = candles.timestamp.dt.tz_convert('Asia/Kolkata').dt.date
    previous = sorted(days[candles.timestamp < start].unique())[-20:]
    seed = candles.loc[(candles.timestamp < start) & days.isin(previous)].to_dict('records')
    rows = candles.loc[(candles.timestamp >= start) & (candles.timestamp < stop)].to_dict('records')
    if not rows:
        raise ValueError('No benchmark candles')
    reads = []
    def reader(a, b, *unused, **kwargs):
        reads.append((str(a), str(b)))
        return snapshots.loc[(snapshots.timestamp >= a) & (snapshots.timestamp < b)].copy()
    def execute(cls, size, label):
        runtime = cls(model, seed)
        if cls is Streaming:
            runtime.option_reader = reader
        output = []; elapsed = []
        for i in tqdm(range(0, len(rows), size), desc=label, unit='batch'):
            begin = perf_counter()
            output.extend(runtime.process_closed_candles(rows[i:i+size]))
            elapsed.append(perf_counter()-begin)
        if hasattr(runtime, 'close'):
            runtime.close()
        return output, dict(seconds=sum(elapsed), batches=len(elapsed), batch_size=size,
            p50_batch_seconds=float(np.median(elapsed)), p95_batch_seconds=float(np.quantile(elapsed,.95)),
            stage_seconds=getattr(runtime,'timings',None), scored_rows=getattr(getattr(runtime,'predictor',None),'scored_rows',None))
    with patch('entry_ai.raw_events.runtime.read_market', reader):
        reference, baseline = execute(Reference, args.reference_batch, 'Reference')
    result, optimized = execute(Streaming, args.stream_batch, 'Streaming')
    if reference != result:
        first = next(i for i,(a,b) in enumerate(zip(reference,result)) if a != b)
        raise AssertionError(f'Exact output/feature/trace mismatch at {rows[first]["timestamp"]}')
    # Paced one-candle prefix remains identical, including after a long seed.
    live = Streaming(model, seed, option_reader=reader)
    latency = []
    for i in tqdm(range(min(32,len(rows))), desc='Single candle parity', unit='candle'):
        begin = perf_counter(); item = live.process_closed_candles([rows[i]])[0]
        latency.append(perf_counter()-begin)
        if item != reference[i]:
            raise AssertionError('Single candle parity failed')
    live.close()
    report = dict(status='passed', model=model.name, start=args.start, stop_exclusive=args.stop,
        candles=len(rows), warmup_candles=len(seed), exact_all_output_parity=True,
        exact_single_candle_parity=True, reference=baseline, streaming=optimized,
        speedup=baseline['seconds']/optimized['seconds'],
        single_candle_seconds={'p50':float(np.median(latency)), 'p95':float(np.quantile(latency,.95))},
        directional_signals=sum(row['ai_signal']!='NO_TRADE' for row in result),
        output_sha256=hashlib.sha256(json.dumps(result,sort_keys=True).encode()).hexdigest(),
        model_freeze_sha256=digest(model/'freeze.json'),
        source_hashes={str(p.relative_to(ROOT)):digest(p) for p in (ROOT/'entry_ai').rglob('*.py')},
        scope='Transport performance and exact behavior parity only; snapshot reader isolates CPU from database/network latency.')
    atomic_json(args.output,report)
    print(f'Runtime parity benchmark complete. Report saved: {args.output}')


if __name__ == '__main__':
    main()
