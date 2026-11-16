"""Direct Dhan HTTP + binary WebSocket protocol. No SDK or order transport."""
import asyncio
import base64
import csv
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import io
import json
import math
import re
import struct
import time
from urllib.parse import urlencode, urlparse

import httpx
from websockets.asyncio.client import connect

from .settings import IST, environment
from .timestamps import decode_trade_time


class BrokerError(RuntimeError):
    """Safe, credential-free message for logs, DB and UI."""


class FeedAuthError(BrokerError):
    pass


ALLOWED = {
    ('GET', '/instrument/NSE_FNO'),
    ('POST', '/optionchain/expirylist'), ('POST', '/optionchain'),
    ('POST', '/marketfeed/quote'), ('POST', '/charts/intraday'),
}


def totp(secret, at=None):
    raw = secret.strip().replace(' ', '').upper()
    key = base64.b32decode(raw + '=' * ((8 - len(raw) % 8) % 8))
    digest = hmac.new(key, struct.pack('>Q', int(time.time() if at is None else at) // 30), hashlib.sha1).digest()
    offset = digest[-1] & 15
    return str((struct.unpack('>I', digest[offset:offset + 4])[0] & 0x7fffffff) % 1000000).zfill(6)


class Dhan:
    def __init__(self, client=None, env=None):
        self.env = environment() if env is None else env
        self.client = client or httpx.AsyncClient(timeout=25)
        self.token = self.env.get('DHAN_ACCESS_TOKEN') or self.env.get('DHAN_TOKEN')
        self.token_until = time.time() + 60 if self.token else 0
        if self.token:
            try:
                payload = self.token.split('.')[1]
                self.token_until = float(json.loads(base64.urlsafe_b64decode(payload + '=' * (-len(payload) % 4)))['exp']) - 60
            except (ValueError, IndexError, KeyError):
                pass
        self.auth_lock = asyncio.Lock()
        self.auth_retry_after = 0
        self.locks = {key: asyncio.Lock() for key in ('chain', 'quote', 'history')}
        self.last = {}

    async def authenticate(self, force=False):
        async with self.auth_lock:
            if not force and self.token and time.time() < self.token_until:
                return self.token
            if time.time() < self.auth_retry_after:
                raise BrokerError('Dhan authentication is cooling down after a rejected request; retry later.')
            client_id = self.env.get('DHAN_CLIENT_ID')
            if not all((client_id, self.env.get('DHAN_PIN'), self.env.get('DHAN_TOTP_SECRET'))):
                raise BrokerError('Dhan credentials missing or token expired. Configure collector credentials or DHAN_ACCESS_TOKEN.')
            try:
                for auth_attempt in range(2):
                    response = await self.client.post('https://auth.dhan.co/app/generateAccessToken', params={
                        'dhanClientId': client_id, 'pin': self.env['DHAN_PIN'],
                        'totp': totp(self.env['DHAN_TOTP_SECRET'])})
                    if response.is_success:
                        payload = response.json()
                        if str(payload.get('message', '')).strip().lower() == 'invalid totp' and auth_attempt == 0:
                            # A code may have expired in transit or been consumed by
                            # the collector. Retry once in the next fresh30s slot.
                            await asyncio.sleep(31 - time.time() % 30)
                            continue
                    break
                if not response.is_success:
                    self.auth_retry_after = time.time() + 60
                    raise BrokerError(f'Dhan authentication rejected (HTTP {response.status_code}).')
                data = response.json()
                self.token = data.get('accessToken')
                if not self.token:
                    self.auth_retry_after = time.time() + 60
                    message = str(data.get('message', 'No access token returned.'))
                    for key in ('DHAN_CLIENT_ID', 'DHAN_PIN', 'DHAN_TOTP_SECRET', 'DHAN_API_KEY', 'DHAN_API_SECRET', 'DHAN_ACCESS_TOKEN'):
                        if self.env.get(key):
                            message = message.replace(self.env[key], '[redacted]')
                    message = re.sub(r'https?://\S+', '[URL redacted]', message)[:200]
                    raise BrokerError('Dhan authentication rejected: ' + message)
                self.token_until = time.time() + 23 * 3600
                return self.token
            except (httpx.HTTPError, ValueError) as exc:
                raise BrokerError('Dhan authentication failed; check credentials and connectivity.') from None

    async def request(self, method, path, payload=None):
        # This allowlist is intentionally narrower than Dhan's API. No /orders,
        # /super/orders, cancellation, position-conversion or other execution paths.
        if (method, path) not in ALLOWED:
            raise BrokerError('Broker endpoint prohibited: this service is paper-only.')
        key = 'chain' if path.startswith('/optionchain') else 'quote' if path.startswith('/marketfeed') else 'history'
        interval = 3.1 if key == 'chain' else 1.05
        async with self.locks[key]:
            await asyncio.sleep(max(0, self.last.get(key, 0) + interval - time.monotonic()))
            for attempt in range(2):
                token = await self.authenticate() if not path.startswith('/instrument') else None
                try:
                    response = await self.client.request(method, 'https://api.dhan.co/v2' + path,
                        headers={'access-token': token, 'client-id': self.env.get('DHAN_CLIENT_ID', '')} if token else {}, json=payload)
                except httpx.HTTPError:
                    raise BrokerError('Dhan data request failed; entries paused until data recovers.') from None
                finally:
                    self.last[key] = time.monotonic()
                if path == '/instrument/NSE_FNO' and response.status_code in (301, 302, 303, 307, 308):
                    # Dhan redirects this public CSV to a signed download URL.
                    # Do not forward the broker's authentication headers there.
                    target = response.headers.get('location', '')
                    parsed = urlparse(target)
                    allowed = (parsed.hostname == 'images.dhan.co' or
                        (parsed.hostname == 's3.ap-south-1.amazonaws.com' and parsed.path.startswith('/dhan-prod-images/')))
                    if parsed.scheme != 'https' or not allowed:
                        raise BrokerError('Unexpected instrument download redirect.')
                    try:
                        response = await self.client.get(target, headers={})
                    except httpx.HTTPError:
                        raise BrokerError('Instrument download failed.') from None
                if response.status_code == 401 and attempt == 0:
                    await self.authenticate(force=True)
                    await asyncio.sleep(interval)
                    continue
                if not response.is_success:
                    raise BrokerError(f'Dhan data request rejected (HTTP {response.status_code}); check token and data entitlement.')
                if path.startswith('/instrument'):
                    return response.text
                try:
                    data = response.json()
                except ValueError:
                    raise BrokerError('Dhan returned invalid data.') from None
                if data.get('status') in ('failure', 'failed', 'error'):
                    raise BrokerError('Dhan returned a data error; inspect subscription/parameters.')
                return data
        raise BrokerError('Dhan token refresh failed.')

    async def history(self, start, end):
        data = await self.request('POST', '/charts/intraday', {
            'securityId': '13', 'exchangeSegment': 'IDX_I', 'instrument': 'INDEX',
            'interval': '1', 'oi': False,
            'fromDate': start.astimezone(IST).strftime('%Y-%m-%d %H:%M:%S'),
            'toDate': end.astimezone(IST).strftime('%Y-%m-%d %H:%M:%S')})
        keys = ['open', 'high', 'low', 'close']
        times = data.get('timestamp', [])
        if any(len(data.get(key, [])) != len(times) for key in keys):
            raise BrokerError('Incomplete Dhan candle arrays.')
        rows = []
        for i, epoch in enumerate(times):
            at = datetime.fromtimestamp(epoch, timezone.utc)
            local = at.astimezone(IST)
            if at + timedelta(minutes=1) > end or local.weekday() > 4 or not '09:15' <= local.strftime('%H:%M') < '15:30':
                continue
            values = {key: float(data[key][i]) for key in keys}
            if at.second or not all(math.isfinite(x) and x > 0 for x in values.values()):
                raise BrokerError('Invalid minute candle received.')
            if values['high'] < max(values.values()) or values['low'] > min(values.values()):
                raise BrokerError('Invalid OHLC range received.')
            rows.append({'timestamp': at.isoformat(), **values, 'volume': 0})
        if len({r['timestamp'] for r in rows}) != len(rows):
            raise BrokerError('Duplicate Dhan minute candles.')
        return sorted(rows, key=lambda r: r['timestamp'])

    async def close(self):
        await self.client.aclose()


def parse_instruments(content):
    reader = csv.DictReader(io.StringIO(content.lstrip('\ufeff')))
    rows = []
    seen = set()
    for original in reader:
        raw = {str(k).strip(): v for k, v in original.items() if k is not None}
        def pick(*names):
            return next((str(raw[n]).strip() for n in names if raw.get(n) not in (None, '', 'NA', 'NaN')), '')
        sid = pick('SECURITY_ID', 'SEM_SMST_SECURITY_ID')
        if not sid or not sid.isdigit():
            raise BrokerError('Instrument master lacks valid security IDs.')
        if sid in seen:
            raise BrokerError('Duplicate security ID in NSE_FNO instrument master.')
        seen.add(sid)
        def number(*names):
            try:
                value = float(pick(*names))
                return value if math.isfinite(value) else None
            except ValueError:
                return None
        lot = number('LOT_SIZE', 'SEM_LOT_UNITS')
        tick_paise = number('TICK_SIZE', 'SEM_TICK_SIZE')
        rows.append({'security_id': sid,
            'symbol': pick('UNDERLYING_SYMBOL', 'SYMBOL_NAME', 'SM_SYMBOL_NAME'),
            'expiry': pick('SM_EXPIRY_DATE', 'SEM_EXPIRY_DATE')[:10] or None,
            'strike': number('STRIKE_PRICE', 'SEM_STRIKE_PRICE'),
            'option_type': pick('OPTION_TYPE', 'SEM_OPTION_TYPE'),
            'lot_size': int(lot) if lot and lot.is_integer() else None,
            # Dhan support documents scrip-master tick sizes in paise.
            'tick_size': tick_paise / 100 if tick_paise is not None else None, 'raw': raw})
    if not rows:
        raise BrokerError('Empty or unsupported instrument master; existing snapshot preserved.')
    return rows


def decode_packets(message, received_at=None):
    """Dhan v2 little-endian packets; supports multiple packets per message."""
    if not isinstance(message, bytes):
        return []
    received = received_at or datetime.now(timezone.utc)
    if received.tzinfo is None:
        raise BrokerError('Market-feed reception time must include a timezone.')
    received = received.astimezone(timezone.utc)
    offset = 0
    result = []
    while offset < len(message):
        if len(message) - offset < 8:
            raise BrokerError('Truncated market-feed header.')
        code, length, segment, security = struct.unpack_from('<BHBI', message, offset)
        if length < 8 or offset + length > len(message):
            raise BrokerError('Invalid market-feed packet length.')
        packet = message[offset:offset + length]
        offset += length
        if code == 50:
            reason = struct.unpack_from('<H', packet, 8)[0] if len(packet) >= 10 else 0
            if reason in (807, 808, 809):
                raise FeedAuthError('Dhan market-feed authentication expired; reconnecting.')
            raise BrokerError('Dhan market feed disconnected; entries paused.')
        if code not in (1, 2, 4, 8):
            continue
        if len(packet) < 12:
            raise BrokerError('Truncated price packet.')
        row = {'security_id': str(security), 'segment': segment,
               'ltp': struct.unpack_from('<f', packet, 8)[0], 'received_at': received.isoformat(),
               'source': 'DHAN_WEBSOCKET'}
        if code == 2 and len(packet) >= 16:
            row.update(decode_trade_time(struct.unpack_from('<I', packet, 12)[0], 'DHAN_WS_IST_WALL_EPOCH'))
        if code in (4, 8):
            if len(packet) < (162 if code == 8 else 50):
                raise BrokerError('Truncated quote/depth packet.')
            row.update(decode_trade_time(struct.unpack_from('<I', packet, 14)[0], 'DHAN_WS_IST_WALL_EPOCH'))
            row.update(last_quantity=struct.unpack_from('<H', packet, 12)[0],
                       average_price=struct.unpack_from('<f', packet, 18)[0],
                       volume=struct.unpack_from('<I', packet, 22)[0],
                       total_sell_quantity=struct.unpack_from('<I', packet, 26)[0],
                       total_buy_quantity=struct.unpack_from('<I', packet, 30)[0])
            ohlc_at = 46 if code == 8 else 34
            row['day_ohlc'] = dict(zip(('open', 'close', 'high', 'low'), struct.unpack_from('<ffff', packet, ohlc_at)))
        if code == 8:
            row.update(open_interest=struct.unpack_from('<I', packet, 34)[0],
                       highest_open_interest=struct.unpack_from('<I', packet, 38)[0],
                       lowest_open_interest=struct.unpack_from('<I', packet, 42)[0])
            depth = [struct.unpack_from('<IIHHff', packet, 62 + i * 20) for i in range(5)]
            row.update(bid=depth[0][4], ask=depth[0][5], bid_quantity=depth[0][0], ask_quantity=depth[0][1],
                       depth=[{'bid_quantity': d[0], 'ask_quantity': d[1], 'bid': d[4], 'ask': d[5]} for d in depth])
        if not math.isfinite(row['ltp']) or row['ltp'] <= 0:
            continue
        def safe(value):
            if isinstance(value, float) and not math.isfinite(value):
                return None
            if isinstance(value, dict):
                return {k: safe(v) for k, v in value.items()}
            if isinstance(value, list):
                return [safe(v) for v in value]
            return value
        result.append(safe(row))
    return result


class Feed:
    def __init__(self, dhan, callback, state_callback):
        self.dhan = dhan
        self.callback = callback
        self.state_callback = state_callback
        self.wanted = {('IDX_I', '13'): 15}
        self.quotes = {}
        self.connected = False

    def subscribe(self, security_id):
        # Keep the index and the one currently selected/open option only.
        self.wanted = {('IDX_I', '13'): 15, ('NSE_FNO', str(security_id)): 21}

    async def loop(self):
        delay = 1
        while True:
            try:
                token = await self.dhan.authenticate()
                query = urlencode({'version': 2, 'token': token,
                                   'clientId': self.dhan.env.get('DHAN_CLIENT_ID', ''), 'authType': 2})
                async with connect('wss://api-feed.dhan.co?' + query, ping_interval=15,
                                   ping_timeout=15, open_timeout=15, max_size=1048576) as ws:
                    self.connected = True
                    self.state_callback('connected')
                    delay = 1
                    sent = {}
                    while True:
                        for key, code in list(sent.items()):
                            if key not in self.wanted:
                                await ws.send(json.dumps({'RequestCode': code + 1, 'InstrumentCount': 1,
                                    'InstrumentList': [{'ExchangeSegment': key[0], 'SecurityId': key[1]}]}))
                                del sent[key]
                        for key, code in list(self.wanted.items()):
                            if key not in sent:
                                await ws.send(json.dumps({'RequestCode': code, 'InstrumentCount': 1,
                                    'InstrumentList': [{'ExchangeSegment': key[0], 'SecurityId': key[1]}]}))
                                sent[key] = code
                        try:
                            message = await asyncio.wait_for(ws.recv(), timeout=1)
                        except asyncio.TimeoutError:
                            continue
                        for quote in decode_packets(message):
                            segment = {0: 'IDX_I', 2: 'NSE_FNO'}.get(quote['segment'])
                            if (segment, quote['security_id']) not in self.wanted:
                                continue
                            self.quotes[f"{quote['segment']}:{quote['security_id']}"] = quote
                            await self.callback(quote)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                # Never log the websocket URL: its query contains credentials.
                status = getattr(getattr(exc, 'response', None), 'status_code', None)
                if isinstance(exc, FeedAuthError) or status in (401, 403):
                    self.dhan.token_until = 0
                self.connected = False
                self.quotes.clear()
                self.state_callback('reconnecting; entries paused')
                await asyncio.sleep(delay)
                delay = min(30, delay * 2)
            finally:
                self.connected = False
