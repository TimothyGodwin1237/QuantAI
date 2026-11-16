import asyncio
from datetime import datetime, timedelta
from hashlib import sha256
import json

import httpx

from app.controller import Controller
from app.db import metadata, signals, decisions
from app.dhan import BrokerError, Dhan
from app.settings import IST, PaperSettings
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool
from app.db import Store

NOW = datetime(2026, 11, 16, 10, 0, 4, tzinfo=IST)


def test_no_trade_persisted_in_unified_log_and_cursor_reused():
    async def check():
        engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
        metadata.create_all(engine)
        store = Store(engine)
        config = {'id': 'rules', 'version': 1, 'parameters': {'fixture': True}}
        session = store.session('2026-11-16', {'rule': config, 'paper': PaperSettings().model_dump()})
        decision_at = NOW.replace(second=0)
        decision = {'signal': 'NO TRADE', 'as_of': decision_at.isoformat(), 'reasons': ['PULLBACK_RECOVERY']}
        calls = []
        def handler(request):
            calls.append(json.loads(request.content))
            return httpx.Response(200, json={'decision': decision, 'rule_state': {'active_until': None},
                'config_hash': sha256(json.dumps(config['parameters'], sort_keys=True).encode()).hexdigest()})
        class Broker:
            async def history(self, *args):
                return [{'timestamp': (decision_at - timedelta(minutes=1)).isoformat(),
                         'open': 100., 'high': 101., 'low': 99., 'close': 100., 'volume': 0}]
            async def close(self): pass
        control = Controller(store, Broker(), httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url='http://rules'), clock=lambda: NOW)
        control.session = session
        control.feed.connected = True
        control.enabled = True
        queue = asyncio.Queue(maxsize=10)
        control.clients.add(queue)
        await control.poll_candles()
        await control.poll_candles()
        assert len(calls) == 1
        assert store.rows(signals) == []
        logs = store.rows(decisions)
        assert len(logs) == 1 and logs[0]['signal'] == 'NO TRADE'
        detail = store.decision_detail(logs[0]['id'])
        assert any(r['code'] == 'PULLBACK_RECOVERY' and r['status'] == 'FAIL' for r in detail['reasons'])
        assert any(r['stage'] == 'PAPER_ENTRY' and r['status'] == 'SKIPPED' for r in detail['reasons'])
        assert control.latest_decision == decision
        assert store.session('2026-11-16')['state']['last_as_of'] == decision_at.isoformat()
        messages = []
        while not queue.empty(): messages.append(queue.get_nowait())
        assert any(m['type'] == 'decision' and m['data']['signal'] == 'NO TRADE' for m in messages)
        assert any(m['type'] == 'decision_log' for m in messages)
        await control.close()
        engine.dispose()
    asyncio.run(check())


def test_auth_failure_redacts_credentials_and_has_cooldown():
    async def check():
        calls = []
        def handler(request):
            calls.append(request)
            return httpx.Response(200, json={'status': 'error', 'message': 'Token unavailable for client private-client and pin secret-pin'})
        d = Dhan(httpx.AsyncClient(transport=httpx.MockTransport(handler)), {
            'DHAN_CLIENT_ID': 'private-client', 'DHAN_PIN': 'secret-pin',
            'DHAN_TOTP_SECRET': 'GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ'})
        for i in range(2):
            try:
                await d.authenticate()
                raise AssertionError('Authentication should fail')
            except BrokerError as exc:
                assert 'private-client' not in str(exc) and 'secret-pin' not in str(exc)
        assert len(calls) == 1
        await d.close()
    asyncio.run(check())


def test_failed_recent_warmup_cannot_activate_a_session():
    async def check():
        engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
        metadata.create_all(engine)
        store = Store(engine)
        header = store.begin_fetch('2026-11-16')
        store.save_instruments(header, [], 'fixture')
        store.session('2026-11-16', {'rule': {'warmup_sessions': 6}, 'paper': PaperSettings().model_dump()})
        class Unavailable:
            async def history(self, *args): raise BrokerError('Recent warm-up unavailable')
            async def close(self): pass
        control = Controller(store, Unavailable(), clock=lambda: NOW)
        try:
            await control.prepare()
            raise AssertionError('Warm-up failure must block activation')
        except BrokerError:
            assert control.session is None and control.feed_task is None
            assert store.rows(signals) == []
        await control.close()
        engine.dispose()
    asyncio.run(check())
