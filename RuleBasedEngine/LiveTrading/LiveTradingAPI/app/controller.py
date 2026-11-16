"""Single-process session coordinator. Signal rules remain in RuleBasedEngineAPI."""
import asyncio
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import time

import httpx

from .dhan import BrokerError, Feed, parse_instruments
from .paper import close_result, contract_selection_policy, quote_checks, readiness, select_candidates, tick_quote
from .settings import IST, PaperSettings
from .timestamps import decode_trade_time, quote_timing


def now_utc():
    return datetime.now(timezone.utc)


class Controller:
    def __init__(self, store, dhan, rule_client=None, clock=now_utc):
        self.store, self.dhan, self.clock = store, dhan, clock
        self.rule = rule_client or httpx.AsyncClient(base_url='http://127.0.0.1:3006', timeout=60)
        self.feed = Feed(dhan, self.on_quote, self.feed_state)
        self.enabled = False
        self.session = None
        self.feed_task = None
        self.worker = None
        self.fetch_lock = asyncio.Lock()
        self.trade_lock = asyncio.Lock()
        self.status = {'state': 'idle', 'feed': 'disconnected', 'message': 'Paper-only. Start scanning to connect live data.'}
        self.latest_decision = None
        self.last_error = None
        self.last_poll = 0
        self.repair_required = True
        self.clients = set()
        self.last_tick_push = 0
        self.close_requested = False
        self.pending_ticks = []
        self.last_monitor = 0
        self.warmup_rows = []
        self.diagnostic_tasks = set()
        self.diagnostic_lock = asyncio.Lock()

    def feed_state(self, state):
        self.status['feed'] = state
        if state != 'connected':
            self.repair_required = True

    async def emit(self, kind, data):
        message = {'type': kind, 'data': data}
        for queue in list(self.clients):
            if queue.full():
                # State refresh replaces old UI updates; backend execution never waits for a browser.
                try:
                    queue.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            queue.put_nowait(message)

    async def state(self):
        open_trade = await asyncio.to_thread(self.store.open_trade)
        balance = await asyncio.to_thread(self.store.balance)
        option_quote = self.feed.quotes.get('2:' + str(open_trade['data']['contract']['security_id'])) if open_trade else None
        mark = None
        if open_trade and option_quote and 'bid' in option_quote:
            settings = PaperSettings.model_validate(open_trade['data']['settings'])
            checks = quote_checks(option_quote, open_trade['data']['quantity'], settings, self.clock())
            if checks['FRESH_RECEIVED_AT'] and checks['FRESH_TRADE_AT'] and checks['VALID_BID_ASK']:
                mark = round((option_quote['bid'] - open_trade['data']['entry']) * open_trade['data']['quantity'], 2)
        return {'mode': 'PAPER ONLY', 'broker_orders_enabled': False,
                'enabled': self.enabled, **self.status, 'server_time': self.clock().isoformat(),
                'balance': balance, 'open_trade': open_trade,
                'last_decision': self.latest_decision, 'session': self.session,
                'instruments': await asyncio.to_thread(self.store.fetch_status, self.clock().astimezone(IST).date()),
                'settings': await asyncio.to_thread(self.store.settings),
                'effective_session_settings': PaperSettings.model_validate(self.session['snapshot']['paper']).model_dump() if self.session else None,
                'quote': self.feed.quotes.get('0:13'),
                'option_quote': option_quote, 'unrealized_gross_pnl': mark}

    async def fetch_instruments(self):
        async with self.fetch_lock:
            day = self.clock().astimezone(IST).date()
            header = await asyncio.to_thread(self.store.begin_fetch, day)
            if header['isFetched']:
                return await asyncio.to_thread(self.store.fetch_status, day)
            self.status['message'] = 'Downloading and validating today’s instrument master…'
            await self.emit('status', await self.state())
            content = await self.dhan.request('GET', '/instrument/NSE_FNO')
            rows = await asyncio.to_thread(parse_instruments, content)
            if not any(r['symbol'] == 'NIFTY' and r['option_type'] in ('CE', 'PE') for r in rows):
                raise BrokerError('Instrument master has no NIFTY options. Snapshot not activated.')
            checksum = sha256(content.encode()).hexdigest()
            await asyncio.to_thread(self.store.save_instruments, header, rows, checksum)
            await asyncio.to_thread(self.store.event, 'INSTRUMENTS_FETCHED', f'Saved {len(rows)} instrument rows for {day}.')
            self.status['message'] = 'Instrument master ready.'
            return await asyncio.to_thread(self.store.fetch_status, day)

    async def ensure_feed(self):
        if self.feed_task is None or self.feed_task.done():
            self.feed_task = asyncio.create_task(self.feed.loop())
        trade = await asyncio.to_thread(self.store.open_trade)
        if trade:
            self.feed.subscribe(trade['data']['contract']['security_id'])

    async def check_data(self):
        """Read-only broker diagnostics. Never creates a signal or a paper entry."""
        await self.fetch_instruments()
        available = await self.dhan.request('POST', '/optionchain/expirylist',
            {'UnderlyingScrip': 13, 'UnderlyingSeg': 'IDX_I'})
        day = str(self.clock().astimezone(IST).date())
        expiry = next(iter(sorted(x for x in available.get('data', []) if x >= day)), None)
        if not expiry:
            raise BrokerError('No active NIFTY expiry returned.')
        chain = await self.dhan.request('POST', '/optionchain',
            {'UnderlyingScrip': 13, 'UnderlyingSeg': 'IDX_I', 'Expiry': expiry})
        data = chain.get('data') or {}
        if not data.get('oc') or not data.get('last_price'):
            raise BrokerError('Option chain is empty or missing its underlying price.')
        strike, pair = min(data['oc'].items(), key=lambda item: abs(float(item[0]) - float(data['last_price'])))
        option = pair.get('ce') or pair.get('pe') or {}
        sid = option.get('security_id')
        if not sid:
            raise BrokerError('Option chain contains no usable security ID.')
        quote = await self.rest_quote(sid)
        await asyncio.to_thread(self.store.snapshot, None, {
            'kind': 'read_only_connectivity_check', 'expiry': expiry, 'strike': strike,
            'option': option, 'quote': quote})
        result = {'expiry': expiry, 'chain_strikes': len(data['oc']),
                  'spot': data['last_price'], 'sample_security_id': str(sid),
                  'greek_fields': sorted((option.get('greeks') or {}).keys()),
                  'iv': option.get('implied_volatility'), 'quote_available': bool(quote),
                  'message': 'Dhan expiry, option chain and quote requests completed. No trade created.'}
        await asyncio.to_thread(self.store.event, 'DATA_CHECK', result['message'])
        return result

    async def prepare(self):
        day = self.clock().astimezone(IST).date()
        await self.fetch_instruments()
        existing = await asyncio.to_thread(self.store.session, day)
        if existing is None:
            try:
                response = await self.rule.get('/api/signals/config')
                response.raise_for_status()
                rule_config = response.json()
            except (httpx.HTTPError, ValueError):
                raise BrokerError('RuleBasedEngineAPI unavailable on port3006. Start it before scanning.') from None
            snapshot = {'rule': rule_config, 'paper': await asyncio.to_thread(self.store.settings),
                        'frozen_at': self.clock().isoformat(), 'mode': 'paper',
                        'execution': 'Fresh ask/bid plus configured adverse slippage. No queue/latency fill guarantee.'}
            snapshot['hash'] = sha256(json.dumps(snapshot, sort_keys=True).encode()).hexdigest()
            existing = await asyncio.to_thread(self.store.session, day, snapshot)
        # The historical collector may be months behind. Fetch fresh preceding
        # sessions from Dhan rather than seed today's indicators from stale July data.
        count = existing['snapshot']['rule'].get('warmup_sessions', 6)
        start = self.clock().astimezone(IST).replace(hour=0, minute=0, second=0, microsecond=0)
        prior = await self.dhan.history(start - timedelta(days=min(89, max(21, count * 3))), start)
        prior_days = sorted({datetime.fromisoformat(r['timestamp']).astimezone(IST).date() for r in prior})
        if len(prior_days) < count:
            self.session = None
            raise BrokerError('Insufficient recent Dhan warm-up sessions; new entries blocked.')
        keep = set(prior_days[-count:])
        self.warmup_rows = [r for r in prior if datetime.fromisoformat(r['timestamp']).astimezone(IST).date() in keep]
        await asyncio.to_thread(self.store.save_candles, self.warmup_rows)
        self.session = existing
        await self.ensure_feed()
        self.repair_required = True
        self.status['state'] = 'monitoring'
        self.status['message'] = 'Waiting for a fresh completed NIFTY candle. Session settings are frozen.'
        await asyncio.to_thread(self.store.event, 'SESSION_READY', f'Paper session {day} ready; rule revision frozen.')

    async def start(self):
        self.enabled = True
        self.status['message'] = 'Paper scanning enabled; preparing data during regular trading hours.'
        await asyncio.to_thread(self.store.event, 'SCANNING_ENABLED', 'User enabled paper scanning. No broker orders.')
        return await self.state()

    async def pause(self):
        async with self.trade_lock:
            self.enabled = False
        self.status['state'] = 'paused'
        self.status['message'] = 'New entries paused. Existing paper position monitoring continues.'
        await asyncio.to_thread(self.store.event, 'SCANNING_PAUSED', self.status['message'])
        return await self.state()

    async def rule_decision(self, candle_rows, as_of):
        cfg = self.session['snapshot']['rule']
        try:
            response = await self.rule.post('/api/signals/evaluate', json={
                'config_id': cfg['id'], 'config_version': cfg['version'], 'as_of': as_of.isoformat(),
                'candles': candle_rows,
                'active_until': self.session['state'].get('active_until')})
            response.raise_for_status()
            data = response.json()
        except (httpx.HTTPError, ValueError):
            raise BrokerError('Rule signal evaluation failed; no entry permitted.') from None
        expected = sha256(json.dumps(cfg['parameters'], sort_keys=True).encode()).hexdigest()
        if data.get('config_hash') != expected:
            raise BrokerError('Frozen rule configuration hash mismatch; scanning blocked.')
        return data

    async def poll_candles(self):
        now = self.clock()
        local = now.astimezone(IST)
        # Fetch closed minutes after a small publication allowance. The live feed
        # drives charts and exits; authoritative intraday candles drive rules.
        cutoff = (now - timedelta(seconds=3)).replace(second=0, microsecond=0)
        day_start = local.replace(hour=9, minute=15, second=0, microsecond=0)
        if cutoff <= day_start:
            return
        cursor = self.session['state'].get('last_as_of')
        if cursor and cutoff <= datetime.fromisoformat(cursor) and not self.repair_required:
            return
        try:
            rows = await self.dhan.history(day_start, cutoff)
        except Exception:
            await self.blocked(cutoff, 'MARKET_DATA_REQUEST_FAILED',
                'Dhan completed-candle history request failed; rule evaluation was not attempted.')
            raise
        if not rows:
            self.status.update(state='waiting_market_data', message='No completed regular-session candles; no entries.')
            await self.blocked(cutoff, 'NO_COMPLETED_MARKET_DATA', self.status['message'])
            return
        await asyncio.to_thread(self.store.save_candles, rows)
        latest = datetime.fromisoformat(rows[-1]['timestamp']) + timedelta(minutes=1)
        await self.emit('candles', rows)
        if (now - latest).total_seconds() > 90:
            self.status.update(state='stale_candles', message='Completed NIFTY candles are stale; new entries blocked.')
            await self.blocked(cutoff, 'STALE_CANDLES', self.status['message'], {'latest_candle_close': latest.isoformat()})
            return
        if not self.feed.connected:
            self.status.update(state='waiting_feed', message='Live feed disconnected; new entries blocked.')
            await self.blocked(cutoff, 'FEED_DISCONNECTED', self.status['message'])
            return
        if cursor and latest <= datetime.fromisoformat(cursor):
            self.repair_required = False
            return
        # On bootstrap/recovery, do NOT execute historical intraday signals.
        # Only the latest completed decision can be considered for entry.
        try:
            result = await self.rule_decision(self.warmup_rows + rows, latest)
        except Exception:
            await self.blocked(cutoff, 'RULE_SERVICE_EVALUATION_FAILED',
                'Rule service request or frozen configuration validation failed. Rule decision unavailable.', kind='EVALUATION_ERROR')
            raise
        decision = result['decision']
        self.latest_decision = decision
        saved, new, log = await asyncio.to_thread(self.store.record_decision, self.session['id'], decision, result)
        await self.emit('decision_log', {'id': log['id']})
        self.session['state'].update(last_as_of=latest.isoformat(), **result['rule_state'])
        if decision['signal'] in ('CALL', 'PUT'):
            # Candidate is persisted before cursor so crashes cannot create duplicates.
            await asyncio.to_thread(self.store.save_state, self.session['id'], self.session['state'])
            if new:
                await self.emit('signal', saved)
                try:
                    await self.consider(saved)
                except Exception:
                    await asyncio.to_thread(self.store.update_signal, saved['id'], 'ERROR',
                        dict(decision, readiness={'passed': False, 'rejected': ['DATA_OR_PROCESSING_ERROR']}))
                    await self.emit('decision_log', {'id': log['id']})
                    raise
                finally:
                    await self.schedule_diagnostics(log, decision)
        else:
            await asyncio.to_thread(self.store.save_state, self.session['id'], self.session['state'])
            if new: await self.schedule_diagnostics(log, decision)
        self.repair_required = False
        self.status.update(state='monitoring', message='All completed-candle decisions and their reasons are recorded.')
        await self.emit('decision', decision)

    async def blocked(self, as_of, code, message, observed=None, kind='DATA_GUARD'):
        _, new, log = await asyncio.to_thread(self.store.record_decision, self.session['id'],
            {'signal': 'NO TRADE', 'as_of': as_of.isoformat(), 'reasons': [code]},
            {'message': message, 'observed': observed, 'rule_evaluated': False}, kind + ':' + code)
        if new:
            await self.emit('decision_log', {'id': log['id']})
            await self.schedule_diagnostics(log, log['data']['decision'])

    async def schedule_diagnostics(self, log, decision):
        from .option_diagnostics import collect
        await asyncio.to_thread(self.store.diagnostic_state, log['id'], 'PENDING',
            queued_at=self.clock().isoformat(), actual_rule_signal=decision['signal'], read_only=True)
        # Capture this immutable session, not whatever session is active later.
        task = asyncio.create_task(collect(self, log['id'], decision, self.session))
        self.diagnostic_tasks.add(task)
        task.add_done_callback(self.diagnostic_tasks.discard)

    async def reject(self, saved, reasons, extra=None):
        data = {**saved['data'], **(extra or {}), 'readiness': {'passed': False, 'rejected': reasons},
                'paper_settings': self.session['snapshot']['paper']}
        await asyncio.to_thread(self.store.update_signal, saved['id'], 'REJECTED', data)
        await self.emit('readiness', {'signal_id': saved['id'], **data})
        await self.emit('decision_log', {'signal_id': saved['id']})

    async def consider(self, saved):
        decision = saved['data']
        if decision['signal'] not in ('CALL', 'PUT') or decision.get('diagnostic_only'):
            raise ValueError('NO TRADE and diagnostic branches cannot create a paper entry')
        settings = PaperSettings.model_validate(self.session['snapshot']['paper'])
        if await asyncio.to_thread(self.store.open_trade):
            await self.reject(saved, ['PAPER_POSITION_ALREADY_OPEN'])
            return
        if not self.enabled or (self.clock() - datetime.fromisoformat(decision['as_of'])).total_seconds() > settings.signal_max_age_seconds:
            await self.reject(saved, ['SCANNING_PAUSED_OR_SIGNAL_STALE'])
            return
        await asyncio.to_thread(self.store.trace, saved['id'], 'EXPIRY_LOOKUP', 'EXPIRY_REQUEST', 'INFO',
            'Requesting available expiries from Dhan.')
        expiry_data = await self.dhan.request('POST', '/optionchain/expirylist',
            {'UnderlyingScrip': 13, 'UnderlyingSeg': 'IDX_I'})
        day = str(self.clock().astimezone(IST).date())
        expiries = sorted(x for x in expiry_data.get('data', []) if x >= day)
        if not expiries:
            await self.reject(saved, ['NO_AVAILABLE_EXPIRY'])
            return
        expiry = expiries[0]
        await asyncio.to_thread(self.store.trace, saved['id'], 'CONTRACT_SELECTION', 'EXPIRY_SELECTED', 'PASS',
            'Selected the nearest available unexpired expiry.', {'available': expiries, 'selected': expiry})
        await asyncio.to_thread(self.store.trace, saved['id'], 'OPTION_CHAIN', 'CHAIN_REQUEST', 'INFO',
            'Requesting the selected expiry option chain.', {'expiry': expiry})
        chain = await self.dhan.request('POST', '/optionchain',
            {'UnderlyingScrip': 13, 'UnderlyingSeg': 'IDX_I', 'Expiry': expiry})
        greek_at = self.clock()
        chain_data = chain.get('data') or {}
        header = await asyncio.to_thread(self.store.fetch_status, day)
        contracts = await asyncio.to_thread(self.store.contracts, header['id'])
        selection_checks = []
        selection_policy = contract_selection_policy(chain_data, decision['price'], settings)
        selected = select_candidates(chain_data, contracts, decision['signal'], decision['price'], expiry, settings, selection_checks)
        exclusions = {}
        for item in selection_checks:
            for code, passed in item['checks'].items():
                if not passed: exclusions[code] = exclusions.get(code, 0) + 1
        await asyncio.to_thread(self.store.trace, saved['id'], 'CONTRACT_SELECTION', 'CONTRACT_SCREENING',
            'PASS' if selected else 'FAIL',
            'Restricted strikes to the configured distance from NIFTY before checking metadata, IV and Greeks. No distant fallback is allowed.',
            {'expiry': expiry, 'selection_policy': selection_policy, 'rejected_by_filter': exclusions,
             'contracts': selection_checks}, settings.model_dump())
        await asyncio.to_thread(self.store.snapshot, saved['id'], {'kind': 'chain', 'expiry': expiry,
            'data': chain_data, 'received_at': greek_at.isoformat()})
        if not selected:
            await self.reject(saved, ['NO_ELIGIBLE_CONTRACT_OR_GREEKS'], {'expiry': expiry})
            return
        await asyncio.to_thread(self.store.trace, saved['id'], 'CONTRACT_SELECTION', 'CONTRACTS_ELIGIBLE', 'PASS',
            'Contracts passed metadata and Greek checks; checking nearest ATM candidates.',
            {'expiry': expiry, 'candidates': [{'security_id': c['contract']['security_id'],
             'strike': c['contract']['strike'], 'option': c['option']} for c in selected]}, settings.model_dump())
        attempts = []
        for candidate in selected:
            sid = candidate['contract']['security_id']
            self.feed.subscribe(sid)
            # Require a Full packet received AFTER this candidate was selected.
            selected_at = self.clock()
            await asyncio.to_thread(self.store.trace, saved['id'], 'QUOTE_AND_RISK', 'QUOTE_REQUEST', 'INFO',
                'Waiting for a fresh Full-feed quote; REST quote is the fallback.', {'security_id': sid})
            quote = None
            for _ in range(30):
                current = self.feed.quotes.get('2:' + sid)
                if current and 'ask' in current and datetime.fromisoformat(current['received_at']) >= selected_at:
                    quote = current
                    break
                await asyncio.sleep(.1)
            quote = await self.entry_quote(saved['id'], sid, quote, settings)
            await asyncio.to_thread(self.store.snapshot, saved['id'], {'kind': 'entry_quote', 'security_id': sid,
                                                                      'quote': quote})
            report = readiness(decision, candidate, quote,
                await asyncio.to_thread(self.store.balance), settings, self.clock(), greek_at)
            attempts.append({'security_id': sid, 'strike': candidate['contract']['strike'], 'report': report,
                             'quote': quote, 'greeks': candidate['option'], 'checked_at': self.clock().isoformat()})
            await asyncio.to_thread(self.store.check_report, saved['id'], attempts[-1], settings.model_dump())
            if not report['passed']:
                continue
            async with self.trade_lock:
                # No await between the final pause/feed/quote check and ledger entry
                # except serialized DB work; callback only manages existing positions.
                if not self.enabled or not self.feed.connected:
                    await asyncio.to_thread(self.store.trace, saved['id'], 'ENTRY_DECISION', 'FINAL_ENTRY_STATE', 'FAIL',
                        'Scanning paused or live feed disconnected before the final paper-entry check.',
                        {'enabled': self.enabled, 'feed_connected': self.feed.connected})
                    break
                report = readiness(decision, candidate, quote, await asyncio.to_thread(self.store.balance),
                                   settings, self.clock(), greek_at)
                await asyncio.to_thread(self.store.check_report, saved['id'],
                    {**attempts[-1], 'report': report, 'phase': 'FINAL_RECHECK'}, settings.model_dump())
                if not report['passed']:
                    continue
                contract = {k: v for k, v in candidate['contract'].items() if k != 'raw'}
                data = {**report, 'contract': contract, 'side': decision['signal'],
                    'entry_at': self.clock().isoformat(), 'settings': settings.model_dump(),
                    'greeks': candidate['option']['greeks'], 'iv': candidate['option']['implied_volatility'],
                    'entry_quote': quote, 'session_id': self.session['id'], 'mode': 'PAPER',
                    'simulation_note': 'Assumed ask/bid fill plus adverse slippage; no broker order or queue simulation.'}
                ident = await asyncio.to_thread(self.store.enter, saved['id'], data)
                await asyncio.to_thread(self.store.update_signal, saved['id'], 'OPEN',
                    dict(decision, selected_contract=contract, readiness=report, attempts=attempts,
                         paper_settings=settings.model_dump()))
                await self.emit('trade', {'id': ident, 'status': 'OPEN', 'data': data})
                await self.emit('decision_log', {'signal_id': saved['id']})
                return
        await self.reject(saved, ['NO_CONTRACT_PASSED_READINESS'], {'attempts': attempts})

    async def wait_for_quote_clock(self, quote):
        # Some second-resolution LTTs lead this machine by a fraction of a
        # second. Wait, then revalidate against real time; NEVER clamp the age,
        # shift a timestamp based on freshness, or permit negative age.
        age = quote_timing(quote, self.clock())['trade_age_seconds']
        if age is not None and -1 <= age < 0:
            wait = -age + .01
            await asyncio.sleep(wait)
            quote = {**quote, 'timestamp_wait_requested_seconds': wait}
        return quote

    async def entry_quote(self, signal_id, security_id, websocket_quote, settings):
        quote = await self.wait_for_quote_clock(websocket_quote)
        checks = quote_checks(quote, 0, settings, self.clock())
        if quote is None or not (checks['FRESH_RECEIVED_AT'] and checks['FRESH_TRADE_AT']):
            if websocket_quote is not None:
                await asyncio.to_thread(self.store.snapshot, signal_id,
                    {'kind': 'unusable_websocket_quote', 'security_id': security_id, 'quote': websocket_quote,
                     'quote_timing': quote_timing(websocket_quote, self.clock())})
            await asyncio.to_thread(self.store.trace, signal_id, 'QUOTE_AND_RISK', 'REST_TIMESTAMP_FALLBACK', 'INFO',
                'Full-feed quote is missing or its timestamp failed strict freshness; requesting a REST quote for the same contract.',
                {'security_id': security_id, 'websocket_timing': quote_timing(websocket_quote, self.clock())},
                {'minimum_age_seconds': 0, 'maximum_age_seconds': settings.quote_max_age_seconds})
            quote = await self.wait_for_quote_clock(await self.rest_quote(security_id))
        return quote

    async def rest_quote(self, security_id):
        return (await self.rest_quotes([security_id])).get(str(security_id), {})

    async def rest_quotes(self, security_ids):
        requested = self.clock().astimezone(timezone.utc)
        data = await self.dhan.request('POST', '/marketfeed/quote', {'NSE_FNO': [int(sid) for sid in security_ids]})
        received = self.clock().astimezone(timezone.utc)
        rows = data.get('data', {}).get('NSE_FNO', {}) or {}
        return {str(sid): self.parse_rest_quote(str(sid), rows.get(str(sid), {}), requested, received) for sid in security_ids}

    @staticmethod
    def parse_rest_quote(security_id, item, requested, received):
        try:
            buy, sell = item['depth']['buy'][0], item['depth']['sell'][0]
            return {'security_id': str(security_id), 'segment': 2, 'ltp': item['last_price'],
                'bid': buy['price'], 'ask': sell['price'], 'bid_quantity': buy['quantity'],
                'ask_quantity': sell['quantity'],
                **decode_trade_time(item.get('last_trade_time'), 'DHAN_REST_IST_DATETIME'),
                'requested_at': requested.isoformat(), 'received_at': received.isoformat(), 'source': 'REST_SNAPSHOT',
                'raw_response': item}
        except (KeyError, ValueError, IndexError, TypeError):
            return {}

    async def on_quote(self, quote):
        # Persist decoded subscribed data in batches; no NO TRADE decisions here.
        self.pending_ticks.append(quote)
        if len(self.pending_ticks) > 10000:
            self.enabled = False
            self.status['message'] = 'Tick persistence backlog; new entries paused.'
            batch, self.pending_ticks = self.pending_ticks, []
            try:
                await asyncio.to_thread(self.store.save_ticks, batch)
            except Exception:
                self.pending_ticks = batch + self.pending_ticks
                raise
        if time.monotonic() - self.last_tick_push > .25:
            await self.emit('tick', quote)
            self.last_tick_push = time.monotonic()
        if quote.get('segment', 2) == 2 and time.monotonic() - self.last_monitor > .1:
            self.last_monitor = time.monotonic()
            await self.monitor_position(quote)

    async def monitor_position(self, quote=None):
        async with self.trade_lock:
            trade = await asyncio.to_thread(self.store.open_trade)
            if not trade:
                return
            data = trade['data']
            sid = str(data['contract']['security_id'])
            quote = quote if quote and quote['security_id'] == sid and quote.get('segment', 2) == 2 else self.feed.quotes.get('2:' + sid)
            now = self.clock()
            settings = PaperSettings.model_validate(data['settings'])
            tests = quote_checks(quote, data['quantity'], settings, now)
            # Exit does not require a tight spread or sufficient ask size. A fresh
            # bid with enough size is required; no stale/synthetic stop fill.
            if not all(tests[k] for k in ('FRESH_RECEIVED_AT', 'FRESH_TRADE_AT', 'VALID_BID_ASK', 'BID_DEPTH')):
                if 'position_warning' not in self.status:
                    await asyncio.to_thread(self.store.trace, trade['signal_id'], 'PAPER_EXIT', 'EXIT_QUOTE_UNAVAILABLE', 'FAIL',
                        'Paper exit cannot be evaluated or filled without a fresh valid bid and sufficient bid depth.',
                        {'checks': tests, 'quote': quote}, settings.model_dump())
                    await self.emit('decision_log', {'signal_id': trade['signal_id']})
                self.status['position_warning'] = 'Fresh executable bid unavailable; paper exit is pending, not assumed filled.'
                return
            if 'position_warning' in self.status:
                await asyncio.to_thread(self.store.trace, trade['signal_id'], 'PAPER_EXIT', 'EXIT_QUOTE_RECOVERED', 'PASS',
                    'Fresh executable bid recovered; normal exit checks resumed.', {'checks': tests, 'quote': quote})
                await self.emit('decision_log', {'signal_id': trade['signal_id']})
            self.status.pop('position_warning', None)
            bid = tick_quote(quote, data['contract']['tick_size'])['bid']
            held = (now - datetime.fromisoformat(data['entry_at'])).total_seconds()
            reason = ('MANUAL' if self.close_requested else 'SL' if bid <= data['stop'] else
                      'TP' if bid >= data['target'] else 'TIME_LIMIT' if held >= settings.max_hold_minutes * 60 else
                      'SESSION_EXIT' if now.astimezone(IST).strftime('%H:%M') >= settings.exit_cutoff else None)
            if reason:
                result = close_result(trade, quote, now, reason)
                if await asyncio.to_thread(self.store.exit, trade['id'], result):
                    await asyncio.to_thread(self.store.update_signal, trade['signal_id'], 'CLOSED',
                        {'trade_id': trade['id'], 'exit_reason': reason, 'net_pnl': result['net_pnl']})
                    await asyncio.to_thread(self.store.snapshot, trade['signal_id'], {'kind': 'exit_quote', 'quote': quote})
                    await self.emit('trade', {'id': trade['id'], 'status': 'CLOSED', 'data': result})
                    await self.emit('decision_log', {'signal_id': trade['signal_id']})
                self.close_requested = False

    async def loop(self):
        # Existing paper positions survive restarts; never silently mark them closed.
        await asyncio.to_thread(self.store.recover_candidates)
        await asyncio.to_thread(self.store.recover_diagnostics)
        while True:
            try:
                if self.pending_ticks:
                    batch, self.pending_ticks = self.pending_ticks, []
                    try:
                        await asyncio.to_thread(self.store.save_ticks, batch)
                    except Exception:
                        self.pending_ticks = batch + self.pending_ticks
                        raise
                now = self.clock().astimezone(IST)
                opened = await asyncio.to_thread(self.store.open_trade)
                if opened:
                    await self.ensure_feed()
                    await self.monitor_position()
                if self.enabled:
                    if now.weekday() > 4 or not '09:00' <= now.strftime('%H:%M') < '15:30':
                        self.status.update(state='waiting_session', message='Waiting for a regular weekday session (09:00 preparation, 09:15 candles).')
                    else:
                        if self.session is None or self.session['date'] != str(now.date()):
                            await self.prepare()
                        if now.strftime('%H:%M') >= '09:15' and time.monotonic() - self.last_poll >= 5:
                            self.last_poll = time.monotonic()
                            await self.poll_candles()
                self.last_error = None
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                message = str(exc) if isinstance(exc, BrokerError) else 'Paper engine operation failed; inspect backend and database availability.'
                self.status.update(state='error', message=message)
                if message != self.last_error:
                    try:
                        await asyncio.to_thread(self.store.event, 'ENGINE_ERROR', message)
                    except Exception:
                        pass  # DB may be unavailable; never report a fabricated saved event.
                self.last_error = message
                await asyncio.sleep(10)
            try:
                await self.emit('status', await self.state())
            except Exception:
                self.status.update(state='database_unavailable', message='Database unavailable; new entries blocked until recovery.')
                await self.emit('status', {**self.status, 'mode': 'PAPER ONLY',
                    'broker_orders_enabled': False, 'enabled': self.enabled})
            await asyncio.sleep(1)

    async def close(self):
        for task in (self.worker, self.feed_task):
            if task:
                task.cancel()
        for task in (self.worker, self.feed_task):
            if task:
                try:
                    await task
                except asyncio.CancelledError:
                    pass
        tasks = list(self.diagnostic_tasks)
        for task in tasks: task.cancel()
        if tasks: await asyncio.gather(*tasks, return_exceptions=True)
        if self.pending_ticks:
            await asyncio.to_thread(self.store.save_ticks, self.pending_ticks)
            self.pending_ticks = []
        await self.rule.aclose()
        await self.dhan.close()
