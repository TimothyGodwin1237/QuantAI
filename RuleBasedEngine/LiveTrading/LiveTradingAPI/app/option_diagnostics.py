"""Read-only option audit for EVERY decision, never a paper-entry executor.

Both CALL/CE and PUT/PE branches are hypothetical checks. This module never
subscribes the option feed, changes rule state, reserves capital or enters trades.
"""
import asyncio
from .audit import MESSAGES
from .dhan import BrokerError
from .paper import contract_selection_policy, finite, readiness, select_candidates
from .settings import IST, PaperSettings

STAGES = ('EXPIRY_LOOKUP', 'OPTION_CHAIN', 'CONTRACT_SELECTION', 'PREMIUM_QUOTES', 'READINESS')


async def collect(control, ident, decision, session):
    store = control.store
    completed = set()
    stage = 'EXPIRY_LOOKUP'
    reports = []

    async def trace(code, status, message, observed=None, expected=None, side=None):
        await asyncio.to_thread(store.decision_trace, ident, 'DIAGNOSTIC_' + stage,
            code, status, message, observed, expected, side)

    async def finish(status, error=None):
        # Always record the last gate, including on upstream data failure.
        await asyncio.to_thread(store.decision_trace, ident, 'FINAL_ENTRY_GATE',
            'NO_TRADE_ENTRY_BLOCKED' if decision['signal'] == 'NO TRADE' else 'DIAGNOSTICS_NEVER_ENTER',
            'SKIPPED' if decision['signal'] == 'NO TRADE' else 'INFO',
            'NO TRADE: entry is prohibited, even if a hypothetical option passes all checks.'
            if decision['signal'] == 'NO TRADE' else
            'Read-only collection cannot create a trade. Actual CALL/PUT execution uses its independent guarded entry path.',
            {'actual_rule_signal': decision['signal'], 'diagnostic_only': True},
            {'actual_signal_required': ['CALL', 'PUT'], 'all_execution_checks_required': True})
        await asyncio.to_thread(store.diagnostic_state, ident, status,
            finished_at=control.clock().isoformat(), reports=reports, error=error)
        control.status.pop('diagnostics_warning', None)
        await control.emit('decision_log', {'id': ident})

    try:
        async with control.diagnostic_lock:
            await asyncio.to_thread(store.diagnostic_state, ident, 'RUNNING',
                started_at=control.clock().isoformat(), actual_rule_signal=decision['signal'], read_only=True)
            await control.emit('decision_log', {'id': ident})
            settings = PaperSettings.model_validate(session['snapshot']['paper'])
            expected = settings.model_dump()
            await trace('EXPIRY_REQUEST', 'INFO', 'Read-only: requesting available expiries for this decision.')
            expiries = await control.dhan.request('POST', '/optionchain/expirylist',
                {'UnderlyingScrip': 13, 'UnderlyingSeg': 'IDX_I'})
            await asyncio.to_thread(store.diagnostic_snapshot, ident, 'EXPIRIES', expiries)
            day = str(control.clock().astimezone(IST).date())
            available = sorted(e for e in expiries.get('data', []) if e >= day)
            if not available: raise ValueError('No unexpired expiry available')
            expiry = available[0]
            await trace('EXPIRY_SELECTED', 'PASS', 'Read-only: nearest unexpired expiry selected.',
                        {'available': available, 'selected': expiry})
            completed.add(stage)

            stage = 'OPTION_CHAIN'
            await trace('CHAIN_REQUEST', 'INFO', 'Read-only: requesting full CE/PE option chain.', {'expiry': expiry})
            chain_response = await control.dhan.request('POST', '/optionchain',
                {'UnderlyingScrip': 13, 'UnderlyingSeg': 'IDX_I', 'Expiry': expiry})
            greek_at = control.clock()
            chain = chain_response.get('data') or {}
            snapshot = await asyncio.to_thread(store.diagnostic_snapshot, ident, 'OPTION_CHAIN',
                {'response': chain_response, 'expiry': expiry, 'received_at': greek_at.isoformat()})
            if not isinstance(chain.get('oc'), dict) or not chain['oc']:
                raise ValueError('Option chain unavailable')
            await trace('CHAIN_CAPTURED', 'PASS', 'Full chain stored, including both option sides, premiums, IV and provider Greeks.',
                        {'snapshot_id': snapshot, 'expiry': expiry, 'strikes': len(chain['oc']),
                         'underlying_price': chain.get('last_price'), 'received_at': greek_at.isoformat()})
            completed.add(stage)

            stage = 'CONTRACT_SELECTION'
            header = await asyncio.to_thread(store.fetch_status, day)
            if not header or not header['isFetched']: raise ValueError('Instrument metadata unavailable')
            contracts = await asyncio.to_thread(store.contracts, header['id'])
            policy = contract_selection_policy(chain, decision.get('price'), settings)
            # Use the same security identity already validated by screening.
            # Malformed unrelated strike keys must not abort valid diagnostics.
            options = {str(option.get('security_id')): option
                       for pair in chain['oc'].values() if isinstance(pair, dict)
                       for option in (pair.get('ce'), pair.get('pe')) if isinstance(option, dict)}
            plans = []
            for side in ('CALL', 'PUT'):
                checks = []
                select_candidates(chain, contracts, side, decision.get('price'), expiry, settings, checks)
                by_id = {str(c['security_id']): c for c in contracts
                         if c['expiry'] == expiry and c['option_type'] == ('CE' if side == 'CALL' else 'PE')}
                eligible = [c for c in checks if all(c.get('checks', {}).get(k) for k in
                    ('CONTRACT_METADATA', 'MATCHING_STRIKE', 'STRIKE_DISTANCE'))]
                eligible.sort(key=lambda c: (c['distance_from_reference'], float(c['strike'])))
                # Capture near-ATM premiums even when Greek eligibility fails.
                # This list is for observation, not production entry selection.
                chosen = eligible[:5]
                await trace('CONTRACT_SCREENING', 'PASS' if chosen else 'FAIL',
                    'Hypothetical branch: record nearby contracts even if Greek checks reject entry.',
                    {'expiry': expiry, 'selection_policy': policy, 'contracts': checks,
                     'diagnostic_only': True, 'actual_rule_signal': decision['signal']}, expected, side)
                for item in chosen:
                    contract = by_id[str(item['security_id'])]
                    plans.append((side, {'contract': contract, 'option': options[str(item['security_id'])], 'selection_policy': policy}))
                if not chosen:
                    await asyncio.to_thread(store.decision_trace, ident, 'DIAGNOSTIC_READINESS',
                        'NO_NEARBY_CONTRACT', 'SKIPPED', 'No metadata-matched nearby contract; premium/risk calculation unavailable.',
                        {'diagnostic_only': True}, expected, side)
            completed.add(stage)

            stage = 'PREMIUM_QUOTES'
            ids = list(dict.fromkeys(str(c['contract']['security_id']) for _, c in plans))
            await trace('PREMIUM_REQUEST', 'INFO', 'Read-only: batched REST quotes; no Full-feed subscription changes.',
                        {'security_ids': ids})
            quotes = await control.rest_quotes(ids) if ids else {}
            snapshot = await asyncio.to_thread(store.diagnostic_snapshot, ident, 'PREMIUM_QUOTES',
                {'quotes': quotes, 'received_at': control.clock().isoformat(), 'diagnostic_only': True})
            await trace('PREMIUMS_CAPTURED', 'PASS' if quotes else 'SKIPPED',
                        'Premium responses stored with raw fields and timestamp provenance.',
                        {'snapshot_id': snapshot, 'contracts': len(quotes)})
            completed.add(stage)

            stage = 'READINESS'
            for side, candidate in plans:
                sid = str(candidate['contract']['security_id'])
                q = quotes.get(sid) or {}
                if not finite(q.get('ask')) or q['ask'] <= 0:
                    await trace('PREMIUM_UNAVAILABLE', 'SKIPPED',
                        'No valid ask premium; entry, risk and cost calculations cannot be produced.',
                        {'security_id': sid, 'quote': q, 'diagnostic_only': True}, expected, side)
                    continue
                report = readiness({'signal': side, 'as_of': decision['as_of'], 'price': decision.get('price')},
                    candidate, q, await asyncio.to_thread(store.balance), settings, control.clock(), greek_at)
                attempt = {'security_id': sid, 'strike': candidate['contract']['strike'], 'quote': q,
                    'greeks': candidate['option'], 'report': report, 'diagnostic_only': True,
                    'hypothetical_side': side, 'actual_rule_signal': decision['signal'],
                    'checked_at': control.clock().isoformat()}
                reports.append(attempt)
                for code, passed in report['checks'].items():
                    await trace(code, 'PASS' if passed else 'FAIL',
                        'Hypothetical only: ' + MESSAGES.get(code, code.replace('_', ' ').capitalize()), attempt, expected, side)
            completed.add(stage)
            await finish('COMPLETED')
    except asyncio.CancelledError:
        try:
            await asyncio.to_thread(store.diagnostic_state, ident, 'INTERRUPTED', finished_at=control.clock().isoformat())
        finally:
            raise
    except Exception as exc:
        # Never persist raw HTTP exceptions containing authentication URLs.
        error = str(exc) if isinstance(exc, BrokerError) else 'Required broker data or processing unavailable.'
        try:
            await trace('DIAGNOSTIC_DATA_UNAVAILABLE', 'FAIL',
                        'Read-only diagnostics failed at this step. ' + error + ' No diagnostic trade can be created.',
                        {'failed_stage': stage, 'error': error, 'diagnostic_only': True})
            for missing in STAGES:
                if missing not in completed and missing != stage:
                    await asyncio.to_thread(store.decision_trace, ident, 'DIAGNOSTIC_' + missing,
                        'UPSTREAM_DATA_UNAVAILABLE', 'SKIPPED', 'Not completed because a required earlier step failed.')
            await finish('FAILED', 'Data unavailable at ' + stage + ': ' + error)
        except Exception:
            control.status['diagnostics_warning'] = 'Option diagnostics could not be persisted; check database connectivity.'
