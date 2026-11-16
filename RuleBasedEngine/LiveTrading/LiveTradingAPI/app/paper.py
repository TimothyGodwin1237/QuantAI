"""Deterministic readiness checks and ask-to-bid paper execution."""
from datetime import datetime
from math import ceil, floor, isfinite

from .settings import IST, PaperSettings
from .timestamps import quote_timing


def finite(value):
    return isinstance(value, (int, float)) and isfinite(value)


def tick_quote(quote, tick):
    """Restore instrument tick precision after binary float32 decoding.

    Raw quotes remain in the audit log; a float32 value100.050003 is the
    exchange's100.05 tick, not an instruction to pay another whole tick.
    """
    result = dict(quote or {})
    for key in ('bid', 'ask'):
        if finite(result.get(key)):
            nearest = round(round(result[key] / tick) * tick, 6)
            if abs(nearest - result[key]) <= tick * .02:
                result[key] = nearest
    return result


def charges(entry, exit_price, quantity, settings):
    """Configurable estimates, with explicit buy/sell breakdown (no expiry exercise)."""
    s = settings
    result = {}
    for side, price in (('buy', entry), ('sell', exit_price)):
        turnover = price * quantity
        brokerage = s.brokerage_per_order
        exchange = turnover * s.exchange_rate
        sebi = turnover * s.sebi_rate
        gst = (brokerage + exchange + sebi) * s.gst_rate
        stamp = turnover * s.stamp_buy_rate if side == 'buy' else 0
        stt = turnover * s.stt_sell_rate if side == 'sell' else 0
        result[side] = {k: round(v, 2) for k, v in {
            'brokerage': brokerage, 'exchange': exchange, 'sebi': sebi, 'gst': gst,
            'stamp': stamp, 'stt': stt}.items()}
    result['total'] = round(sum(sum(result[side].values()) for side in ('buy', 'sell')), 2)
    result['note'] = 'Simulation estimates; frozen configurable rates, not a broker contract note.'
    return result


def quote_checks(quote, quantity, settings, now):
    q = quote or {}
    tests = {}
    timing = quote_timing(q, now)
    for key, age in (('received_at', timing['received_age_seconds']), ('trade_at', timing['trade_age_seconds'])):
        tests['FRESH_' + key.upper()] = age is not None and 0 <= age <= settings.quote_max_age_seconds
    if q.get('trade_time_error'):
        tests['FRESH_TRADE_AT'] = False
    bid, ask = q.get('bid'), q.get('ask')
    tests['VALID_BID_ASK'] = all(finite(v) and v > 0 for v in (bid, ask)) and ask >= bid
    tests['SPREAD_LIMIT'] = bool(tests['VALID_BID_ASK'] and ask - bid <= settings.max_spread + 1e-8)
    tests['ASK_DEPTH'] = finite(q.get('ask_quantity')) and q['ask_quantity'] >= quantity
    tests['BID_DEPTH'] = finite(q.get('bid_quantity')) and q['bid_quantity'] >= quantity
    return tests


def greek_checks(option, side, settings):
    g = option.get('greeks') or {}
    iv = option.get('implied_volatility')
    d = g.get('delta')
    return {
        'VALID_IV': finite(iv) and 0 < iv < 500,
        'VALID_GREEKS': all(finite(g.get(k)) for k in ('delta', 'gamma', 'theta', 'vega'))
                        and g.get('gamma', -1) >= 0 and g.get('vega', -1) >= 0,
        'DELTA_SIDE': finite(d) and (d > 0 if side == 'CALL' else d < 0),
        'DELTA_RANGE': finite(d) and settings.delta_min <= abs(d) <= settings.delta_max,
    }


def contract_selection_policy(chain, spot, settings):
    """A fixed price-distance window, independent of Greek/quote availability.

    Do not find the 'nearest' strike AFTER filtering Greeks across the entire
    chain: bad far-ITM Greeks could otherwise pull entries away from ATM.
    """
    source = 'OPTION_CHAIN_UNDERLYING' if 'last_price' in chain else 'SIGNAL_CLOSE'
    reference = chain.get('last_price') if 'last_price' in chain else spot
    return {'version': 'near_atm_v2', 'reference_source': source,
            'reference_price': reference if finite(reference) and reference > 0 else None,
            'max_strike_distance_points': settings.max_strike_distance_points}


def select_candidates(chain, contracts, side, spot, expiry, settings, diagnostics=None):
    """Nearest eligible strikes within the absolute spot window, then Greeks."""
    policy = contract_selection_policy(chain, spot, settings)
    reference = policy['reference_price']
    if side not in ('CALL', 'PUT') or reference is None:
        if diagnostics is not None:
            diagnostics.append({'checks': {'VALID_REFERENCE_PRICE_AND_SIDE': False}, 'selection_policy': policy})
        return []
    key = 'ce' if side == 'CALL' else 'pe'
    expected_type = 'CE' if side == 'CALL' else 'PE'
    lookup = {str(c['security_id']): c for c in contracts
              if c['expiry'] == expiry and c['option_type'] == expected_type and c.get('symbol') == 'NIFTY'}
    candidates = []
    for strike_text, pair in chain.get('oc', {}).items():
        option = (pair.get(key) or {}) if isinstance(pair, dict) else {}
        contract = lookup.get(str(option.get('security_id')))
        try:
            strike = float(strike_text)
        except (ValueError, TypeError):
            strike = None
        in_window = finite(strike) and strike > 0 and abs(strike - reference) <= settings.max_strike_distance_points
        checks = {'CONTRACT_METADATA': bool(contract and contract['lot_size'] and contract['lot_size'] > 0
                  and contract['tick_size'] and contract['tick_size'] > 0 and finite(contract['strike'])),
                  'MATCHING_STRIKE': bool(contract and finite(strike) and finite(contract['strike']) and abs(strike - contract['strike']) <= .001),
                  'STRIKE_DISTANCE': in_window}
        # Bound the eligible universe BEFORE Greek filtering. Diagnostics keep
        # out-of-window rows, but their Greek checks are explicitly not evaluated.
        if all(checks.values()):
            checks.update(greek_checks(option, side, settings))
        if diagnostics is not None:
            diagnostics.append({'strike': strike_text, 'security_id': option.get('security_id'),
                                'checks': checks, 'iv': option.get('implied_volatility'),
                                'greeks': option.get('greeks'), 'contract_found': bool(contract),
                                'distance_from_reference': abs(strike - reference) if finite(strike) else None,
                                'greek_checks_evaluated': 'VALID_GREEKS' in checks})
        if not all(checks.values()):
            continue
        candidates.append({'contract': contract, 'option': option, 'selection_policy': policy})
    return sorted(candidates, key=lambda x: (abs(x['contract']['strike'] - reference),
                                            x['contract']['strike']))[:5]


def readiness(decision, selected, quote, balance, settings, now, greek_at):
    contract = selected['contract']
    option = selected['option']
    quantity = contract['lot_size'] * settings.lots
    quote = tick_quote(quote, contract['tick_size'])
    tests = greek_checks(option, decision['signal'], settings)
    policy = selected.get('selection_policy') or contract_selection_policy({}, decision.get('price'), settings)
    reference = policy.get('reference_price')
    tests['STRIKE_DISTANCE'] = finite(reference) and finite(contract['strike']) and abs(contract['strike'] - reference) <= settings.max_strike_distance_points
    tests['QUOTE_MATCHES_CONTRACT'] = str((quote or {}).get('security_id', '')) == str(contract['security_id'])
    tests.update(quote_checks(quote, quantity, settings, now))
    age = (now - datetime.fromisoformat(decision['as_of'])).total_seconds()
    tests['FRESH_SIGNAL'] = 0 <= age <= settings.signal_max_age_seconds
    tests['FRESH_GREEKS'] = 0 <= (now - greek_at).total_seconds() <= settings.max_greek_age_seconds
    local = now.astimezone(IST)
    tests['ENTRY_WINDOW'] = local.weekday() < 5 and '09:15' <= local.strftime('%H:%M') < settings.entry_cutoff
    tests['HORIZON_BEFORE_EXIT'] = (local.hour * 60 + local.minute + settings.max_hold_minutes
                                  <= int(settings.exit_cutoff[:2]) * 60 + int(settings.exit_cutoff[3:]))
    tick = contract['tick_size']
    ask = quote.get('ask') if quote else None
    entry = round(ceil((ask + settings.slippage_per_unit) / tick - 1e-8) * tick, 4) if finite(ask) and ask > 0 else 0
    # Round exits to valid price increments. SL trigger does not guarantee fill.
    target = round(ceil((entry + settings.target_rupees) / tick - 1e-8) * tick, 4)
    stop = round(floor((entry - settings.stop_rupees) / tick + 1e-8) * tick, 4)
    tests['VALID_STOP'] = stop > 0
    fees_at_stop = charges(entry, max(0, stop - settings.slippage_per_unit), quantity, settings)
    risk = (entry - stop + settings.slippage_per_unit) * quantity + fees_at_stop['total']
    buy_costs = sum(fees_at_stop['buy'].values())
    tests['RISK_BUDGET'] = risk <= settings.risk_budget
    tests['CAPITAL'] = entry * quantity + buy_costs <= balance
    gain = (target - entry) * quantity - charges(entry, target, quantity, settings)['total']
    tests['POSITIVE_NET_TARGET'] = gain > 0
    delta = option.get('greeks', {}).get('delta')
    scenarios = [{'nifty_change': movement, 'delta_only_premium_change': round(delta * movement, 4)}
                 for movement in (-20, -10, 0, 10, 20)] if finite(delta) else []
    return {'passed': all(tests.values()), 'checks': tests,
            'rejected': [k for k, value in tests.items() if not value],
            'available_balance': balance, 'evaluated_at': now.isoformat(), 'greeks_received_at': greek_at.isoformat(),
            'quote_timing': quote_timing(quote, now),
            'selection_policy': policy,
            'strike_distance_points': abs(contract['strike'] - reference) if finite(reference) and finite(contract['strike']) else None,
            'entry': entry, 'target': target, 'stop': stop, 'quantity': quantity,
            'capital_required': round(entry * quantity + buy_costs, 2),
            'planned_risk': round(risk, 2), 'net_target_estimate': round(gain, 2),
            'scenarios': scenarios,
            'scenario_note': 'Delta-only what-if; not a forecast. Theta time units are not specified in the Dhan field description, so no invented minute-decay estimate.'}


def close_result(trade, quote, now, reason):
    data = dict(trade['data'])
    settings = PaperSettings.model_validate(data['settings'])
    tick = data['contract']['tick_size']
    quote = tick_quote(quote, tick)
    exit_price = round(max(0, floor((quote['bid'] - settings.slippage_per_unit) / tick + 1e-8) * tick), 4)
    fees = charges(data['entry'], exit_price, data['quantity'], settings)
    gross = round((exit_price - data['entry']) * data['quantity'], 2)
    data.update(exit=exit_price, exit_at=now.isoformat(), exit_reason=reason,
                exit_quote=quote, charges=fees, gross_pnl=gross, net_pnl=round(gross - fees['total'], 2))
    return data
