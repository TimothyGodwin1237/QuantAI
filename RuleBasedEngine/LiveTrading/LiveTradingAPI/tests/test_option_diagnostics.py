import asyncio
from datetime import datetime
from datetime import timedelta
from hashlib import sha256
import json

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from app.controller import Controller
from app.db import Store, metadata, signals, trades
from app.main import create_app
from app.dhan import BrokerError
from app.option_diagnostics import collect
from app.settings import IST, PaperSettings

NOW = datetime(2026, 11, 16, 10, 0, 5, tzinfo=IST)


@pytest.fixture
def fixture():
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    metadata.create_all(engine)
    store = Store(engine)
    header = store.begin_fetch('2026-11-16')
    contracts = [{'security_id': str(sid), 'symbol': 'NIFTY', 'expiry': '2026-11-17', 'strike': 25200,
                  'option_type': side, 'lot_size': 65, 'tick_size': .05, 'raw': {}} for sid, side in ((10, 'CE'), (11, 'PE'))]
    store.save_instruments(header, contracts, 'fixture')
    session = store.session('2026-11-16', {'rule': {'id': 'rules', 'version': 1, 'parameters': {}}, 'paper': PaperSettings().model_dump()})
    yield store, session
    engine.dispose()


class Broker:
    def __init__(self, fail=None): self.requests, self.fail = [], fail
    async def close(self): pass
    async def request(self, method, path, payload):
        self.requests.append((path, payload))
        if self.fail == path: raise RuntimeError('private broker exception must not be persisted')
        if path.endswith('expirylist'): return {'data': ['2026-11-17']}
        if path == '/optionchain':
            return {'data': {'last_price': 25184.2, 'oc': {'25200': {key: {
                'security_id': sid, 'last_price': 80, 'top_bid_price': 79.8, 'top_ask_price': 80,
                'implied_volatility': 14, 'greeks': {'delta': delta, 'gamma': .001, 'theta': -15, 'vega': 10}}
                for key, sid, delta in (('ce', 10, .5), ('pe', 11, -.5))}}}}
        if path == '/marketfeed/quote':
            return {'data': {'NSE_FNO': {str(sid): {'last_price': 80, 'last_trade_time': '16/11/2026 10:00:05',
                'depth': {'buy': [{'price': 79.8, 'quantity': 65}], 'sell': [{'price': 80, 'quantity': 65}]}}
                for sid in payload['NSE_FNO']}}}
        raise AssertionError(path)


@pytest.mark.parametrize('side', ['NO TRADE', 'CALL', 'PUT'])
def test_every_signal_collects_both_sides_chain_quotes_and_readiness_without_executing(fixture, side):
    async def check():
        store, session = fixture
        decision = {'signal': side, 'price': 25184.2, 'as_of': NOW.replace(second=0).isoformat(), 'reasons': ['fixture']}
        _, _, log = store.record_decision(session['id'], decision)
        broker = Broker()
        control = Controller(store, broker, clock=lambda: NOW)
        control.session = session
        control.feed.subscribe('777')
        before = dict(control.feed.wanted)
        await control.schedule_diagnostics(log, decision)
        await asyncio.gather(*list(control.diagnostic_tasks))
        detail = store.decision_detail(log['id'])
        state = detail['data']['option_diagnostics']
        assert state['status'] == 'COMPLETED' and state['read_only'] is True
        assert {r['hypothetical_side'] for r in state['reports']} == {'CALL', 'PUT'}
        assert all(r['report']['passed'] for r in state['reports'])
        assert not store.rows(trades)
        assert len(store.rows(signals)) == (0 if side == 'NO TRADE' else 1)
        assert control.feed.wanted == before  # Never replace an open option subscription.
        assert [s['kind'] for s in detail['option_snapshots']] == ['EXPIRIES', 'OPTION_CHAIN', 'PREMIUM_QUOTES']
        reasons = detail['reasons']
        assert any(r['stage'] == 'DIAGNOSTIC_PREMIUM_QUOTES' for r in reasons)
        assert any(r['code'] == 'CAPITAL' and r['side'] == 'CALL' for r in reasons)
        assert any(r['code'] == 'CAPITAL' and r['side'] == 'PUT' for r in reasons)
        assert reasons[-1]['stage'] == 'FINAL_ENTRY_GATE'
        if side == 'NO TRADE':
            assert reasons[-1]['code'] == 'NO_TRADE_ENTRY_BLOCKED'
        assert sum(path == '/marketfeed/quote' for path, _ in broker.requests) == 1
        assert store.option_snapshots(log['id'])[1]['data']['response']['data']['oc']
        await control.close()
    asyncio.run(check())


@pytest.mark.parametrize('path', ['/optionchain/expirylist', '/optionchain', '/marketfeed/quote'])
def test_upstream_errors_record_failure_and_downstream_skips_without_fake_data(fixture, path):
    async def check():
        store, session = fixture
        decision = {'signal': 'NO TRADE', 'price': 25184.2, 'as_of': NOW.isoformat(), 'reasons': []}
        _, _, log = store.record_decision(session['id'], decision)
        control = Controller(store, Broker(path), clock=lambda: NOW)
        await collect(control, log['id'], decision, session)
        detail = store.decision_detail(log['id'])
        assert detail['data']['option_diagnostics']['status'] == 'FAILED'
        assert any(r['code'] == 'DIAGNOSTIC_DATA_UNAVAILABLE' for r in detail['reasons'])
        assert detail['reasons'][-1]['code'] == 'NO_TRADE_ENTRY_BLOCKED'
        assert 'private broker exception' not in str(detail)
        assert not store.rows(trades) and not store.rows(signals)
        await control.close()
    asyncio.run(check())


def test_weak_greeks_still_capture_premiums_and_log_rejection(fixture):
    class WeakGreeks(Broker):
        async def request(self, method, path, payload):
            data = await super().request(method, path, payload)
            if path == '/optionchain':
                for opt in data['data']['oc']['25200'].values(): opt['greeks']['delta'] = 0
            return data
    async def check():
        store, session = fixture
        decision = {'signal': 'NO TRADE', 'price': 25184.2, 'as_of': NOW.isoformat(), 'reasons': []}
        _, _, log = store.record_decision(session['id'], decision)
        control = Controller(store, WeakGreeks(), clock=lambda: NOW)
        await collect(control, log['id'], decision, session)
        detail = store.decision_detail(log['id'])
        assert detail['data']['option_diagnostics']['status'] == 'COMPLETED'
        assert len(detail['data']['option_diagnostics']['reports']) == 2
        assert any(r['code'] == 'DELTA_RANGE' and r['status'] == 'FAIL' for r in detail['reasons'])
        assert not store.rows(trades)
        await control.close()
    asyncio.run(check())


def test_malformed_unrelated_chain_key_does_not_discard_valid_nearby_premiums(fixture):
    class MalformedStrike(Broker):
        async def request(self, method, path, payload):
            data = await super().request(method, path, payload)
            if path == '/optionchain':
                data['data']['oc'] = {'invalid-strike': {}, **data['data']['oc']}
            return data
    async def check():
        store, session = fixture
        decision = {'signal': 'NO TRADE', 'price': 25184.2, 'as_of': NOW.isoformat(), 'reasons': []}
        _, _, log = store.record_decision(session['id'], decision)
        control = Controller(store, MalformedStrike(), clock=lambda: NOW)
        await collect(control, log['id'], decision, session)
        detail = store.decision_detail(log['id'])
        assert detail['data']['option_diagnostics']['status'] == 'COMPLETED'
        assert len(detail['data']['option_diagnostics']['reports']) == 2
        assert not store.rows(trades)
        await control.close()
    asyncio.run(check())


def test_execution_updates_preserve_independent_diagnostics(fixture):
    store, session = fixture
    saved, _, log = store.record_decision(session['id'], {'signal': 'CALL', 'as_of': NOW.isoformat(), 'reasons': []})
    store.diagnostic_state(log['id'], 'COMPLETED', read_only=True)
    store.update_signal(saved['id'], 'REJECTED', {'readiness': {'rejected': ['SPREAD_LIMIT']}})
    detail = store.decision_detail(log['id'])
    assert detail['status'] == 'REJECTED'
    assert detail['data']['option_diagnostics']['status'] == 'COMPLETED'
    assert detail['data']['execution']['readiness']['rejected'] == ['SPREAD_LIMIT']


def test_safe_broker_failure_reason_is_preserved(fixture):
    class Denied(Broker):
        async def request(self, *args):
            raise BrokerError('Dhan data request rejected (HTTP 429); retry later.')
    async def check():
        store, session = fixture
        decision = {'signal': 'NO TRADE', 'as_of': NOW.isoformat(), 'reasons': []}
        _, _, log = store.record_decision(session['id'], decision)
        control = Controller(store, Denied(), clock=lambda: NOW)
        await collect(control, log['id'], decision, session)
        detail = store.decision_detail(log['id'])
        assert 'HTTP 429' in detail['data']['option_diagnostics']['error']
        assert any('HTTP 429' in r['message'] for r in detail['reasons'])
        assert not store.rows(trades)
        await control.close()
    asyncio.run(check())


def test_no_trade_and_diagnostic_results_cannot_enter_even_through_store(fixture):
    store, session = fixture
    with pytest.raises(ValueError): store.enter(None, {'side': 'NO TRADE'})
    saved, _, _ = store.record_decision(session['id'], {'signal': 'CALL', 'as_of': NOW.isoformat(), 'reasons': []})
    with pytest.raises(ValueError): store.enter(saved['id'], {'side': 'CALL', 'diagnostic_only': True})
    with pytest.raises(ValueError): store.enter(saved['id'], {'side': 'NO TRADE'})
    assert not store.rows(trades)


def test_restart_marks_incomplete_diagnostics_instead_of_backfilling_market_data(fixture):
    store, session = fixture
    _, _, log = store.record_decision(session['id'], {'signal': 'NO TRADE', 'as_of': NOW.isoformat(), 'reasons': []})
    store.diagnostic_state(log['id'], 'RUNNING')
    store.recover_diagnostics(); store.recover_diagnostics()
    detail = store.decision_detail(log['id'])
    assert detail['data']['option_diagnostics']['status'] == 'INTERRUPTED'
    assert sum(r['code'] == 'DIAGNOSTICS_INTERRUPTED' for r in detail['reasons']) == 1


def test_snapshot_endpoint_reads_saved_data_only(fixture):
    store, session = fixture
    _, _, log = store.record_decision(session['id'], {'signal': 'NO TRADE', 'as_of': NOW.isoformat(), 'reasons': []})
    store.diagnostic_snapshot(log['id'], 'OPTION_CHAIN', {'fixture': 'persisted'})
    with TestClient(create_app(store.engine, Broker(), run_worker=False)) as client:
        snapshots = client.get(f'/api/decisions/{log["id"]}/option-snapshots').json()
        assert snapshots[0]['data'] == {'fixture': 'persisted'}
        assert client.get('/api/decisions/9999/option-snapshots').status_code == 404


def test_real_poll_path_schedules_no_trade_diagnostics_once_and_keeps_actual_signal(fixture):
    class Candles(Broker):
        async def history(self, *args):
            return [{'timestamp': (NOW.replace(second=0)-timedelta(minutes=1)).isoformat(),
                'open': 25180, 'high': 25190, 'low': 25170, 'close': 25184.2, 'volume': 0}]
    async def check():
        store, session = fixture
        decision = {'signal': 'NO TRADE', 'as_of': NOW.replace(second=0).isoformat(), 'price': 25184.2, 'reasons': ['ADX_STRENGTH']}
        def handler(request):
            return httpx.Response(200, json={'decision': decision, 'rule_state': {'active_until': None},
                'config_hash': sha256(json.dumps({}, sort_keys=True).encode()).hexdigest()})
        broker = Candles()
        control = Controller(store, broker, httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url='http://rules'), clock=lambda: NOW)
        control.session = session; control.enabled = True; control.feed.connected = True
        await control.poll_candles()
        await asyncio.gather(*list(control.diagnostic_tasks))
        await control.poll_candles()
        assert len(broker.requests) == 3
        page = store.decision_page()
        assert page['total'] == 1
        detail = store.decision_detail(page['items'][0]['id'])
        assert detail['signal'] == 'NO TRADE' and detail['status'] == 'NO_TRADE'
        assert detail['data']['option_diagnostics']['status'] == 'COMPLETED'
        assert not store.rows(signals) and not store.rows(trades)
        assert control.latest_decision == decision
        await control.close()
    asyncio.run(check())
