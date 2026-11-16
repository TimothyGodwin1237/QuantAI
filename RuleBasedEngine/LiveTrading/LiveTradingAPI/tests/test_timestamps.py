"""Deterministic protocol fixtures and decision19 regression; no live orders."""
import asyncio
from datetime import datetime, timedelta, timezone
import struct

import pytest
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from app.controller import Controller
from app.db import Store, metadata, quotes, decision_reasons
from app.dhan import Dhan, decode_packets
from app.paper import quote_checks
from app.settings import IST, PaperSettings
from app.timestamps import decode_trade_time, quote_timing

UTC = timezone.utc
NOW = datetime(2026, 11, 16, 8, 46, 8, 960843, tzinfo=UTC)


def feed_epoch(at):
    return int(at.astimezone(IST).replace(tzinfo=UTC).timestamp())


def quote(at=NOW, **values):
    return {'security_id': '45393', 'bid': 66.1, 'ask': 66.3, 'bid_quantity': 65, 'ask_quantity': 65,
            'received_at': at.isoformat(), 'trade_at': at.replace(microsecond=0).isoformat(), **values}


def test_decision_19_put_timestamp_has_correct_source_conversion():
    # This is the preserved 25150PE quote from decision19, not a replayed order.
    raw = int(datetime(2026, 11, 16, 14, 16, 8, tzinfo=UTC).timestamp())
    ws = decode_trade_time(raw, 'DHAN_WS_IST_WALL_EPOCH')
    rest = decode_trade_time('16/11/2026 14:16:08', 'DHAN_REST_IST_DATETIME')
    assert ws['trade_at'] == rest['trade_at'] == '2026-11-16T08:46:08+00:00'
    assert ws['trade_at_raw'] == raw and ws['trade_time_error'] is None
    q = quote(**ws)
    assert quote_checks(q, 65, PaperSettings(), NOW)['FRESH_TRADE_AT']
    assert quote_timing(q, NOW)['trade_age_seconds'] == pytest.approx(.960843)


@pytest.mark.parametrize('code,length,offset', [(2, 16, 12), (4, 50, 14), (8, 162, 14)])
def test_all_feed_packet_types_normalize_ltt_once(code, length, offset):
    packet = bytearray(length)
    struct.pack_into('<BHBI', packet, 0, code, length, 2, 45393)
    struct.pack_into('<f', packet, 8, 66.3)
    struct.pack_into('<I', packet, offset, feed_epoch(NOW))
    row = decode_packets(bytes(packet), NOW)[0]
    assert row['trade_at'] == NOW.replace(microsecond=0).isoformat()
    assert row['trade_at_raw'] == feed_epoch(NOW)
    assert row['trade_time_encoding'] == 'DHAN_WS_IST_WALL_EPOCH'


@pytest.mark.parametrize('source,value', [
    ('DHAN_WS_IST_WALL_EPOCH', 0), ('DHAN_WS_IST_WALL_EPOCH', -1),
    ('DHAN_WS_IST_WALL_EPOCH', 10**30), ('DHAN_WS_IST_WALL_EPOCH', True),
    ('DHAN_REST_IST_DATETIME', '01/01/1980 00:00:00'),
    ('DHAN_REST_IST_DATETIME', 'bad time'), ('DHAN_REST_IST_DATETIME', None)])
def test_invalid_or_sentinel_times_remain_unavailable_and_fail_closed(source, value):
    parsed = decode_trade_time(value, source)
    assert parsed['trade_at'] is None and parsed['trade_time_error']
    assert not quote_checks(quote(**parsed), 65, PaperSettings(), NOW)['FRESH_TRADE_AT']


@pytest.mark.parametrize('age,expected', [(0, True), (5, True), (5.001, False), (-.01, False), (-19800, False), (19800, False)])
def test_strict_freshness_boundaries_have_no_negative_age_tolerance(age, expected):
    q = quote(trade_at=(NOW - timedelta(seconds=age)).isoformat())
    assert quote_checks(q, 65, PaperSettings(), NOW)['FRESH_TRADE_AT'] is expected


def test_naive_missing_and_old_timestamps_are_never_fresh():
    for value in (None, '', '2026-11-16T08:46:08', '1980-01-01T00:00:00+00:00'):
        assert not quote_checks(quote(trade_at=value), 65, PaperSettings(), NOW)['FRESH_TRADE_AT']
    assert not quote_checks(quote(received_at='2026-11-16T08:46:08'), 65, PaperSettings(), NOW)['FRESH_RECEIVED_AT']


def test_conversion_is_not_selected_to_make_a_stale_quote_fresh():
    stale = decode_trade_time(feed_epoch(NOW - timedelta(minutes=2)), 'DHAN_WS_IST_WALL_EPOCH')
    assert quote_timing(quote(**stale), NOW)['trade_age_seconds'] > 120
    assert not quote_checks(quote(**stale), 65, PaperSettings(), NOW)['FRESH_TRADE_AT']
    # A Unix-UTC value must not be auto-detected and flipped to a more convenient convention.
    ordinary_utc = decode_trade_time(int(NOW.timestamp()), 'DHAN_WS_IST_WALL_EPOCH')
    assert quote_timing(quote(**ordinary_utc), NOW)['trade_age_seconds'] > 19800


@pytest.fixture
def store():
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    metadata.create_all(engine)
    yield Store(engine)
    engine.dispose()


def test_small_future_time_is_waited_out_not_clamped_or_immediately_accepted(store, monkeypatch):
    async def check():
        current = [NOW]
        class Broker:
            async def close(self): pass
        control = Controller(store, Broker(), clock=lambda: current[0])
        waits = []
        async def advance(seconds):
            waits.append(seconds)
            current[0] += timedelta(seconds=seconds)
        monkeypatch.setattr('app.controller.asyncio.sleep', advance)
        q = quote(trade_at=(NOW + timedelta(seconds=.4)).isoformat())
        assert not quote_checks(q, 65, PaperSettings(), current[0])['FRESH_TRADE_AT']
        result = await control.wait_for_quote_clock(q)
        assert result['trade_at'] == q['trade_at'] and len(waits) == 1
        assert quote_checks(result, 65, PaperSettings(), current[0])['FRESH_TRADE_AT']
        waits.clear()
        distant = quote(trade_at=(current[0] + timedelta(hours=5.5)).isoformat())
        await control.wait_for_quote_clock(distant)
        assert not waits and not quote_checks(distant, 65, PaperSettings(), current[0])['FRESH_TRADE_AT']
        await control.close()
    asyncio.run(check())


@pytest.mark.parametrize('bad', ['stale', 'invalid', 'future', 'absent'])
def test_invalid_ws_time_falls_back_to_rest_for_same_contract_and_saves_evidence(store, bad):
    async def check():
        session = store.session('2026-11-16', {'paper': {}, 'rule': {}})
        saved, _ = store.add_signal(session['id'], {'signal': 'PUT', 'as_of': NOW.isoformat(), 'reasons': []})
        class Broker:
            async def close(self): pass
        control = Controller(store, Broker(), clock=lambda: NOW)
        calls = []
        async def rest(sid):
            calls.append(sid)
            return quote(source='REST_SNAPSHOT')
        control.rest_quote = rest
        broken = {'stale': quote(trade_at=(NOW - timedelta(seconds=10)).isoformat()),
                  'invalid': quote(trade_at=None, trade_time_error='MISSING_OR_SENTINEL_TRADE_TIME'),
                  'future': quote(trade_at=(NOW + timedelta(hours=5.5)).isoformat()), 'absent': None}[bad]
        result = await control.entry_quote(saved['id'], '45393', broken, PaperSettings())
        assert calls == ['45393'] and result['source'] == 'REST_SNAPSHOT'
        assert quote_checks(result, 65, PaperSettings(), NOW)['FRESH_TRADE_AT']
        assert bool(store.rows(quotes)) == (bad != 'absent')
        assert store.rows(decision_reasons)[0]['code'] == 'REST_TIMESTAMP_FALLBACK'
        await control.close()
    asyncio.run(check())


def test_rest_snapshot_records_response_reception_and_invalid_raw_time(store):
    async def check():
        current = [NOW]
        class Broker:
            async def close(self): pass
            async def request(self, *args):
                current[0] += timedelta(seconds=2)
                return {'data': {'NSE_FNO': {'45393': {'last_price': 66.2,
                    'last_trade_time': '01/01/1980 00:00:00',
                    'depth': {'buy': [{'price': 66.1, 'quantity': 65}], 'sell': [{'price': 66.3, 'quantity': 65}]}}}}}
        control = Controller(store, Broker(), clock=lambda: current[0])
        result = await control.rest_quote('45393')
        assert result['requested_at'] == NOW.isoformat()
        assert result['received_at'] == (NOW + timedelta(seconds=2)).isoformat()
        assert result['trade_at'] is None and result['trade_at_raw'] == '01/01/1980 00:00:00'
        assert not quote_checks(result, 65, PaperSettings(), current[0])['FRESH_TRADE_AT']
        await control.close()
    asyncio.run(check())


def test_historical_chart_epochs_remain_true_utc():
    async def check():
        start = datetime(2026, 11, 16, 3, 45, tzinfo=UTC)
        d = Dhan(env={})
        async def request(*args):
            return {'timestamp': [int(start.timestamp())], 'open': [100], 'high': [101], 'low': [99], 'close': [100]}
        d.request = request
        rows = await d.history(start, start + timedelta(minutes=1))
        assert rows[0]['timestamp'] == start.isoformat()
        await d.close()
    asyncio.run(check())
