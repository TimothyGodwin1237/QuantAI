"""Synthetic isolated database fixtures; never insert fixture decisions into live DB."""
import pytest
import asyncio
from datetime import datetime, timedelta
from sqlalchemy import create_engine, select
from sqlalchemy.pool import StaticPool
from fastapi.testclient import TestClient

from app.db import Store, metadata, decisions, decision_reasons, signals
from app.main import create_app
from app.controller import Controller
from app.settings import IST


@pytest.fixture
def store():
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    metadata.create_all(engine)
    yield Store(engine)
    engine.dispose()


def fixture(store, side='NO TRADE', minute=0):
    session = store.session('2026-11-16', {'rule': {'version': 2}, 'paper': {}})
    decision = {'as_of': f'2026-11-16T10:{minute:02d}:00+05:30', 'signal': side,
                'reasons': ['ADX_STRENGTH'] if side == 'NO TRADE' else ['PULLBACK_RECOVERY']}
    response = {'diagnostics': {'checks_by_direction': {
        'CALL': {'ADX_STRENGTH': False, 'PULLBACK_RECOVERY': True},
        'PUT': {'ADX_STRENGTH': False, 'PULLBACK_RECOVERY': False}},
        'observed': {'adx': 20}, 'required': {'adx_threshold': 25}}}
    return session, decision, response


def test_all_signals_share_table_idempotent_reasons_and_frozen_snapshot(store):
    for i, side in enumerate(('CALL', 'PUT', 'NO TRADE')):
        session, decision, response = fixture(store, side, i)
        saved, new, log = store.record_decision(session['id'], decision, response)
        assert new
        assert bool(saved) == (side != 'NO TRADE')
        assert store.record_decision(session['id'], decision, response)[1] is False
        detail = store.decision_detail(log['id'])
        assert detail['session_snapshot']['rule']['version'] == 2
        check = next(r for r in detail['reasons'] if r['code'] == 'ADX_STRENGTH' and r['side'] == 'CALL')
        assert check['observed']['adx'] == 20 and check['expected']['adx_threshold'] == 25
    assert len(store.rows(decisions)) == 3 and len(store.rows(signals)) == 2
    # Same instant expressed in UTC must not create a duplicate log.
    decision['as_of'] = '2026-11-16T04:32:00+00:00'
    assert store.record_decision(session['id'], decision, response)[1] is False
    assert store.decision_page(signal='NO TRADE')['total'] == 1


def test_status_and_failed_stage_follow_paper_lifecycle_and_restart(store):
    session, decision, response = fixture(store, 'CALL')
    saved, _, log = store.record_decision(session['id'], decision, response)
    store.trace(saved['id'], 'OPTION_CHAIN', 'CHAIN_REQUEST', 'INFO', 'Request started')
    store.update_signal(saved['id'], 'ERROR', {'readiness': {'rejected': ['DATA_OR_PROCESSING_ERROR']}})
    assert store.decision_detail(log['id'])['failed_stage'] == 'OPTION_CHAIN'
    store.update_signal(saved['id'], 'OPEN', {'readiness': {'passed': True}})
    assert store.decision_detail(log['id'])['failed_stage'] is None
    store.update_signal(saved['id'], 'CLOSED', {'trade_id': 99, 'exit_reason': 'TP', 'net_pnl': 100})
    detail = store.decision_detail(log['id'])
    assert detail['status'] == 'CLOSED'
    assert detail['data']['execution']['net_pnl'] == 100
    assert any(r['stage'] == 'PAPER_EXIT' and r['code'] == 'CLOSED' for r in detail['reasons'])
    session, decision, _ = fixture(store, 'PUT', 1)
    saved, _, log = store.record_decision(session['id'], decision)
    store.recover_candidates()
    assert store.decision_detail(log['id'])['status'] == 'INTERRUPTED'


def test_atomic_reason_failure_does_not_leave_partial_directional_or_log_rows(store, monkeypatch):
    session, decision, response = fixture(store, 'CALL')
    def fail(*args): raise RuntimeError('fixture insert failure')
    monkeypatch.setattr(store, '_reasons', fail)
    with pytest.raises(RuntimeError): store.record_decision(session['id'], decision, response)
    assert not store.rows(signals) and not store.rows(decisions)


def test_additive_backfill_preserves_old_signals_and_is_idempotent(store):
    session, decision, _ = fixture(store, 'PUT')
    with store.transaction() as conn:
        ident = conn.execute(signals.insert().values(session_id=session['id'], as_of=decision['as_of'],
            side='PUT', status='REJECTED', data={**decision, 'readiness': {'rejected': ['NO_AVAILABLE_EXPIRY']}})).inserted_primary_key[0]
    store.backfill_decisions(); store.backfill_decisions()
    assert len(store.rows(decisions)) == 1 and store.rows(signals)[0]['id'] == ident
    detail = store.decision_detail(store.rows(decisions)[0]['id'])
    assert detail['status'] == 'REJECTED' and detail['failed_stage'] == 'EXPIRY_LOOKUP'
    assert any(r['stage'] == 'LEGACY_IMPORT' for r in detail['reasons'])


def test_decision_api_filters_pagination_search_detail_and_dates(store):
    class Broker:
        async def close(self): pass
    for i, side in enumerate(('CALL', 'PUT', 'NO TRADE')):
        session, decision, response = fixture(store, side, i)
        store.record_decision(session['id'], decision, response)
    with TestClient(create_app(store.engine, Broker(), run_worker=False)) as client:
        page = client.get('/api/decisions?limit=1&offset=1').json()
        assert page['total'] == 3 and len(page['items']) == 1
        assert page['counts'] == {'CALL': 1, 'PUT': 1, 'NO TRADE': 1}
        assert 'data' not in page['items'][0]
        assert client.get('/api/decisions?signal=NO%20TRADE&search=ADX_STRENGTH').json()['total'] == 1
        assert client.get('/api/decisions?start=2026-11-16&end=2026-11-16').json()['total'] == 3
        assert client.get('/api/decisions?start=2026-11-17').json()['total'] == 0
        ident = page['items'][0]['id']
        assert client.get(f'/api/decisions/{ident}').json()['reasons']
        assert client.get('/api/decisions/9999').status_code == 404
        assert client.get('/api/decisions?signal=BAD').status_code == 422
        assert client.get('/api/decisions?start=2026-11-17&end=2026-11-16').status_code == 422


@pytest.mark.parametrize('failure,code', [('empty', 'NO_COMPLETED_MARKET_DATA'), ('stale', 'STALE_CANDLES'),
    ('disconnected', 'FEED_DISCONNECTED'), ('unavailable', 'MARKET_DATA_REQUEST_FAILED')])
def test_data_guards_logged_once_with_explicit_rule_not_evaluated(store, failure, code):
    async def check():
        now = datetime(2026, 11, 16, 10, 0, 4, tzinfo=IST)
        session = store.session('2026-11-16', {'rule': {}, 'paper': {}})
        class Broker:
            async def close(self): pass
            async def history(self, *args):
                if failure == 'unavailable': raise RuntimeError('fixture unavailable')
                if failure == 'empty': return []
                return [{'timestamp': (now.replace(second=0) - timedelta(minutes=5 if failure == 'stale' else 1)).isoformat(),
                         'open': 100, 'high': 101, 'low': 99, 'close': 100, 'volume': 0}]
        control = Controller(store, Broker(), clock=lambda: now)
        control.session = session
        control.feed.connected = failure != 'disconnected'
        async def unexpected(*args): raise AssertionError('Rules must not be evaluated behind a data guard')
        control.rule_decision = unexpected
        for _ in range(2):
            if failure == 'unavailable':
                with pytest.raises(RuntimeError): await control.poll_candles()
            else:
                await control.poll_candles()
        logs = store.rows(decisions)
        assert len(logs) == 1 and logs[0]['signal'] == 'NO TRADE'
        detail = store.decision_detail(logs[0]['id'])
        assert detail['data']['response']['rule_evaluated'] is False
        assert detail['reasons'][0]['code'] == code
        assert not store.rows(signals) and not session['state']
        await control.close()
    asyncio.run(check())
