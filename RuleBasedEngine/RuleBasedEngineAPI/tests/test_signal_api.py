from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from types import SimpleNamespace

import pandas as pd
import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine

from app.engine import RuleState, generate
from app.schemas import ConfigWrite, Rules
from app.signal_api import SignalRequest, evaluate
from app.storage import Store, metadata


def test_adapter_matches_shared_causal_pipeline_and_frozen_revision(tmp_path):
    engine = create_engine('sqlite://')
    metadata.create_all(engine)
    store = Store(engine, tmp_path / 'cache.json')
    saved = store.create_config(ConfigWrite(name='signal API fixture', parameters=Rules()))
    times = pd.date_range('2025-01-02T03:45:00Z', periods=375, freq='min')
    raw = pd.DataFrame({'timestamp': times, 'open': [24000 + i * .1 for i in range(375)],
        'close': [24000.1 + i * .1 for i in range(375)],
        'high': [24001 + i * .1 for i in range(375)], 'low': [23999 + i * .1 for i in range(375)], 'volume': 0})
    as_of = times[149] + pd.Timedelta(minutes=1)
    incoming = raw.iloc[:150].copy()
    payload = {'config_id': saved['id'], 'config_version': 1, 'as_of': as_of.to_pydatetime(),
        'candles': incoming.to_dict('records')}
    data = SignalRequest.model_validate(payload)
    # A badly behaved source may return future rows; the adapter excludes them.
    market = SimpleNamespace(load=lambda *args: raw)
    actual = evaluate(data, store, market)
    expected, _ = generate(incoming, Rules(), as_of, as_of + pd.Timedelta(microseconds=1), observed_at=as_of)
    assert actual['decision'] == expected[-1]
    assert set(actual['diagnostics']['checks_by_direction']) == {'CALL', 'PUT'}
    assert actual['diagnostics']['required']['adx_threshold'] == 25
    assert actual['diagnostics']['observed']['adx'] == actual['decision']['adx']
    changed = raw.copy()
    changed.loc[150:, ['open', 'high', 'low', 'close']] *= 2
    assert evaluate(data, store, SimpleNamespace(load=lambda *args: changed)) == actual
    assert actual['config_version'] == 1 and len(actual['config_hash']) == 64
    assert actual['config_hash'] == sha256(json.dumps(saved['parameters'], sort_keys=True).encode()).hexdigest()
    assert store.rows('live', 0, 100)['total'] == 0  # adapter has no decision persistence
    engine.dispose()


def test_future_unclosed_duplicate_and_naive_candles_rejected():
    base = {'config_id': 'fixture', 'config_version': 1,
            'as_of': '2025-01-02T04:00:00Z', 'candles': [
                {'timestamp': '2025-01-02T03:59:00Z', 'open': 100, 'high': 101, 'low': 99, 'close': 100}]}
    assert SignalRequest.model_validate(base)
    with pytest.raises(ValidationError):
        SignalRequest.model_validate({**base, 'candles': [dict(base['candles'][0], timestamp='2025-01-02T04:00:00Z')]})
    with pytest.raises(ValidationError):
        SignalRequest.model_validate({**base, 'candles': base['candles'] * 2})
    with pytest.raises(ValidationError):
        SignalRequest.model_validate({**base, 'as_of': '2025-01-02T04:00:00'})
