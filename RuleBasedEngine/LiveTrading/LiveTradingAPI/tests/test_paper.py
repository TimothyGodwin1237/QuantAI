import asyncio
from datetime import datetime, timedelta, timezone
import json
import struct

import httpx
import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.pool import StaticPool

from app.controller import Controller
from app.db import Store, fetches, instruments, metadata, signals, trades
from app.dhan import BrokerError, Dhan, decode_packets, parse_instruments, totp
from app.main import create_app
from app.paper import charges, close_result, greek_checks, quote_checks, readiness, select_candidates
from app.settings import IST, PaperSettings

NOW = datetime(2026, 11, 16, 10, 0, 4, tzinfo=IST)
CONTRACT = {'security_id': '100', 'symbol': 'NIFTY', 'option_type': 'CE',
            'expiry': '2026-11-17', 'strike': 26150., 'lot_size': 65, 'tick_size': .05,
            'raw': {'source': 'fixture'}}
OPTION = {'security_id': 100, 'implied_volatility': 12,
          'greeks': {'delta': .5, 'gamma': .001, 'theta': -15, 'vega': 10}}
QUOTE = {'security_id': '100', 'received_at': NOW.isoformat(), 'trade_at': NOW.isoformat(),
         'bid': 99.8, 'ask': 100., 'bid_quantity': 650, 'ask_quantity': 650, 'ltp': 100.}
DECISION = {'signal': 'CALL', 'price': 26148., 'timestamp': (NOW.replace(second=0) - timedelta(minutes=1)).isoformat(),
            'as_of': NOW.replace(second=0).isoformat(), 'reasons': ['fixture']}


@pytest.fixture
def store():
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    metadata.create_all(engine)
    yield Store(engine)
    engine.dispose()


def prepare_store(store):
    header = store.begin_fetch('2026-11-16')
    store.save_instruments(header, [CONTRACT], 'fixture')
    session = store.session('2026-11-16', {'paper': PaperSettings().model_dump(), 'rule': {}})
    return session


def test_readiness_delta_risk_and_freshness():
    settings = PaperSettings()
    selected = {'contract': CONTRACT, 'option': OPTION}
    result = readiness(DECISION, selected, QUOTE, 50000, settings, NOW, NOW)
    assert result['passed']
    assert result['quantity'] == 65 and result['entry'] == 100.05
    assert result['target'] == 110.05 and result['stop'] == 95.05
    assert result['planned_risk'] > 325
    assert not readiness(DECISION, selected, QUOTE, 100, settings, NOW, NOW)['checks']['CAPITAL']
    assert not readiness(DECISION, selected, QUOTE, 50000, PaperSettings(risk_budget=100), NOW, NOW)['passed']
    assert not readiness(DECISION, selected, QUOTE, 50000, settings, NOW + timedelta(seconds=61), NOW)['passed']
    assert not readiness(DECISION, selected, QUOTE, 50000, settings, NOW, NOW - timedelta(seconds=16))['checks']['FRESH_GREEKS']
    assert not quote_checks(dict(QUOTE, bid=90), 65, settings, NOW)['SPREAD_LIMIT']
    assert not quote_checks(dict(QUOTE, ask_quantity=1), 65, settings, NOW)['ASK_DEPTH']
    assert not greek_checks(dict(OPTION, implied_volatility=0), 'CALL', settings)['VALID_IV']
    assert not greek_checks(OPTION, 'PUT', settings)['DELTA_SIDE']


def test_contract_selection_does_not_choose_by_future_outcome():
    chain = {'oc': {'26150.000000': {'ce': OPTION}}}
    assert select_candidates(chain, [CONTRACT], 'CALL', 26148, '2026-11-17', PaperSettings())[0]['contract'] == CONTRACT
    assert not select_candidates(chain, [CONTRACT], 'PUT', 26148, '2026-11-17', PaperSettings())
    assert not select_candidates(chain, [CONTRACT], 'CALL', 26148, '2026-11-24', PaperSettings())


def test_actual_bid_loss_costs_and_tick_rounding():
    settings = PaperSettings()
    trade = {'data': {'entry': 100.05, 'quantity': 65, 'contract': CONTRACT, 'settings': settings.model_dump()}}
    result = close_result(trade, dict(QUOTE, bid=90.03), NOW, 'SL')
    assert result['exit'] == 89.95  # adverse gap is not magically filled at a stop
    assert result['gross_pnl'] == -656.5
    assert result['net_pnl'] < result['gross_pnl']
    assert result['charges']['buy']['stt'] == 0 and result['charges']['sell']['stamp'] == 0
    assert result['charges']['total'] == charges(100.05, 89.95, 65, settings)['total']


def test_float32_quote_does_not_add_an_extra_tick():
    ask = struct.unpack('<f', struct.pack('<f', 100.05))[0]
    result = readiness(DECISION, {'contract': CONTRACT, 'option': OPTION}, dict(QUOTE, ask=ask),
                       50000, PaperSettings(), NOW, NOW)
    assert result['entry'] == 100.10 and result['target'] == 110.10


def test_daily_instruments_atomic_and_no_trade_not_persisted(store):
    session = prepare_store(store)
    header = store.begin_fetch('2026-11-16')
    store.save_instruments(header, [CONTRACT], 'repeat')
    assert store.fetch_status('2026-11-16')['row_count'] == 1
    assert store.fetch_status('2026-11-16')['isFetched']
    assert store.contracts(header['id'])[0]['raw'] == CONTRACT['raw']
    incomplete = store.begin_fetch('2026-11-17')
    with pytest.raises(Exception):
        store.save_instruments(incomplete, [CONTRACT, CONTRACT], 'invalid')
    assert not store.fetch_status('2026-11-17')['isFetched']
    assert not store.contracts(incomplete['id'])
    with pytest.raises(ValueError):
        store.add_signal(session['id'], dict(DECISION, signal='NO TRADE'))
    signal, new = store.add_signal(session['id'], DECISION)
    assert new and not store.add_signal(session['id'], DECISION)[1]
    store.update_signal(signal['id'], 'REJECTED', {'readiness': {'passed': False}})
    assert store.rows(signals)[0]['data']['price'] == DECISION['price']


def test_paper_ledger_survives_restart_and_single_position(store):
    session = prepare_store(store)
    signal, _ = store.add_signal(session['id'], DECISION)
    ident = store.enter(signal['id'], {'entry': 100})
    with pytest.raises(ValueError):
        store.enter(signal['id'], {})
    assert Store(store.engine).open_trade()['id'] == ident
    assert store.exit(ident, {'net_pnl': -400})
    assert not store.exit(ident, {'net_pnl': -900})
    assert store.balance() == 49600


def test_master_units_full_raw_and_malformed():
    data = 'SECURITY_ID,UNDERLYING_SYMBOL,OPTION_TYPE,LOT_SIZE,TICK_SIZE,SM_EXPIRY_DATE,STRIKE_PRICE,EXTRA\n100,NIFTY,CE,65,5,2026-11-17,26150,preserve\n'
    rows = parse_instruments(data)
    assert rows[0]['tick_size'] == .05 and rows[0]['lot_size'] == 65
    assert rows[0]['raw']['EXTRA'] == 'preserve'
    with pytest.raises(BrokerError):
        parse_instruments('invalid\nvalue')


def test_binary_full_packet_and_multiple_frames():
    packet = bytearray(162)
    struct.pack_into('<BHBI', packet, 0, 8, 162, 2, 100)
    struct.pack_into('<f', packet, 8, 100.)
    # Dhan feed stores local IST clock components on a Unix-shaped axis.
    struct.pack_into('<I', packet, 14, int(NOW.replace(tzinfo=timezone.utc).timestamp()))
    for i in range(5):
        struct.pack_into('<IIHHff', packet, 62 + 20 * i, 650, 130, 2, 1, 99.8, 100.)
    rows = decode_packets(bytes(packet) * 2, NOW)
    assert len(rows) == 2 and rows[0]['bid_quantity'] == 650
    assert rows[0]['ask'] == 100 and datetime.fromisoformat(rows[0]['trade_at']) == NOW
    assert rows[0]['bid'] == pytest.approx(99.8, abs=.00001)
    with pytest.raises(BrokerError):
        decode_packets(bytes(packet)[:-1])


def test_transport_blocks_orders_and_redacts_redirect_credentials():
    async def check():
        seen = []
        def handler(request):
            seen.append(request)
            if request.url.host == 'api.dhan.co':
                return httpx.Response(302, headers={'location': 'https://images.dhan.co/api-data/example.csv'})
            return httpx.Response(200, text='CSV')
        d = Dhan(httpx.AsyncClient(transport=httpx.MockTransport(handler)), {'DHAN_CLIENT_ID': 'secret-id'})
        for path in ['/orders', '/super/orders', '/positions', 'https://other/orders']:
            with pytest.raises(BrokerError):
                await d.request('POST', path, {})
        assert not seen
        assert await d.request('GET', '/instrument/NSE_FNO') == 'CSV'
        assert all('access-token' not in req.headers and 'client-id' not in req.headers for req in seen)
        await d.close()
    asyncio.run(check())


def test_rfc_totp():
    assert totp('GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ', 59) == '287082'


class FakeDhan:
    async def close(self):
        pass

    async def request(self, method, path, payload=None):
        if path.endswith('expirylist'):
            return {'data': ['2026-11-17']}
        if path == '/optionchain':
            return {'data': {'oc': {'26150.000000': {'ce': OPTION}}}}
        raise AssertionError(path)


def test_end_to_end_candidate_paper_entry_exit_pause_and_restart(store):
    async def check():
        session = prepare_store(store)
        control = Controller(store, FakeDhan(), clock=lambda: NOW)
        control.session = session
        control.enabled = True
        control.feed.connected = True
        control.feed.quotes['2:100'] = QUOTE
        saved, _ = store.add_signal(session['id'], DECISION)
        await control.consider(saved)
        opened = store.open_trade()
        assert opened and opened['data']['contract']['lot_size'] == 65
        await control.pause()
        assert not control.enabled
        # Pausing entries must not stop exits.
        await control.monitor_position(dict(QUOTE, bid=94.5, ask=94.7))
        assert store.open_trade() is None
        result = store.rows(trades)[0]
        assert result['data']['exit_reason'] == 'SL' and result['net_pnl'] < 0
        assert store.rows(signals)[0]['data']['signal'] == 'CALL'
        assert len(store.rows(signals)) == 1
        await control.close()
    asyncio.run(check())


def test_stale_quotes_never_close_or_create_fabricated_fill(store):
    async def check():
        session = prepare_store(store)
        signal, _ = store.add_signal(session['id'], DECISION)
        store.enter(signal['id'], {'contract': CONTRACT, 'settings': PaperSettings().model_dump(),
            'entry': 100, 'target': 110, 'stop': 95, 'quantity': 65, 'entry_at': NOW.isoformat()})
        control = Controller(store, FakeDhan(), clock=lambda: NOW + timedelta(minutes=10))
        await control.monitor_position(dict(QUOTE, bid=90))
        assert store.open_trade()
        assert 'pending' in control.status['position_warning']
        await control.close()
    asyncio.run(check())


def test_api_settings_websocket_and_no_execution_route(store):
    from fastapi.testclient import TestClient
    with TestClient(create_app(store.engine, FakeDhan(), run_worker=False)) as client:
        assert client.get('/api/health').json()['broker_orders_enabled'] is False
        assert client.post('/api/orders', json={}).status_code == 404
        assert client.put('/api/settings', json={'delta_min': .7, 'delta_max': .4}).status_code == 422
        assert client.put('/api/settings', json={'target_rupees': 12}).status_code == 200
        assert client.get('/api/settings').json()['target_rupees'] == 12
        with client.websocket_connect('/ws/live') as ws:
            snapshot = ws.receive_json()
            assert snapshot['type'] == 'snapshot' and snapshot['data']['signals'] == []
        assert client.get('/api/signals').json() == []
        assert client.post('/api/paper/close').status_code == 409
        assert client.post('/api/start', headers={'origin': 'https://untrusted.example'}).status_code == 403
