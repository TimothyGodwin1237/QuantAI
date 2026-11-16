"""Explain existing decisions without changing any acceptance or execution rule."""
MESSAGES = {
    'COMPLETE_ENTRY_CANDLE': 'All required minutes must be present in the completed entry candle.',
    'HORIZON_INSIDE_SESSION': 'The full prediction horizon must finish inside the regular session.',
    'ENTRY_INDICATORS_READY': 'EMA fast, EMA slow and ADX must be finite after warm-up.',
    'PRICE_VS_FAST_EMA': 'CALL requires close above fast EMA; PUT requires close below fast EMA.',
    'ENTRY_EMA_TREND': 'CALL requires fast EMA above slow EMA; PUT requires the reverse.',
    'ADX_STRENGTH': 'ADX must exceed the frozen configured threshold.',
    'COMPLETED_HIGHER_TREND': 'The latest completed higher candle and its EMAs must agree with the direction.',
    'PULLBACK_RECOVERY': 'Price must touch fast EMA and close back in the direction with a matching candle body.',
    'ATR_EXTENSION': 'Signed distance from fast EMA must be nonnegative and within the configured ATR multiple.',
    'OVERLAPPING_PREDICTION': 'A previous rule prediction is still active; overlapping predictions are disabled.',
    'NO_COMPLETED_ENTRY_CANDLE': 'No entry candle completed at this evaluation time.',
    'PAPER_POSITION_ALREADY_OPEN': 'Only one paper position is allowed; an existing position is open.',
    'SCANNING_PAUSED_OR_SIGNAL_STALE': 'Entries were paused or the signal exceeded the maximum permitted age.',
    'NO_AVAILABLE_EXPIRY': 'The expiry response contained no unexpired NIFTY expiry.',
    'NO_ELIGIBLE_CONTRACT_OR_GREEKS': 'No contract passed instrument metadata, side, strike, IV and Greek checks.',
    'STRIKE_DISTANCE': 'Strike must remain within max_strike_distance_points of the recorded NIFTY reference; distant fallback is prohibited.',
    'QUOTE_MATCHES_CONTRACT': 'Quote security ID must match the selected option contract security ID.',
    'NO_CONTRACT_PASSED_READINESS': 'None of the examined contracts passed every quote, capital and risk check.',
    'DATA_OR_PROCESSING_ERROR': 'Processing failed before a paper entry completed. No raw credential-bearing exception is stored.',
    'INTERRUPTED': 'The service restarted before this candidate finished; delayed entry is prohibited.',
    'VALID_IV': 'Provider implied volatility must be finite, greater than zero and below 500.',
    'VALID_GREEKS': 'Delta, gamma, theta and vega must all be finite; gamma and vega must be nonnegative.',
    'DELTA_SIDE': 'CALL delta must be positive; PUT delta must be negative.',
    'DELTA_RANGE': 'Absolute delta must lie within the frozen delta_min and delta_max bounds.',
    'FRESH_RECEIVED_AT': 'Quote reception age must be nonnegative and within quote_max_age_seconds.',
    'FRESH_TRADE_AT': 'Provider last-trade age must be nonnegative and within quote_max_age_seconds.',
    'VALID_BID_ASK': 'Bid and ask must be finite, positive and not crossed (ask >= bid).',
    'SPREAD_LIMIT': 'Ask minus bid must not exceed max_spread.',
    'ASK_DEPTH': 'Displayed ask quantity must cover the entire paper entry quantity.',
    'BID_DEPTH': 'Displayed bid quantity must cover the entire paper exit quantity.',
    'FRESH_SIGNAL': 'Signal age must be nonnegative and within signal_max_age_seconds.',
    'FRESH_GREEKS': 'Option-chain response age must be within max_greek_age_seconds.',
    'ENTRY_WINDOW': 'Entries must occur on a weekday between 09:15 IST and the frozen entry cutoff.',
    'HORIZON_BEFORE_EXIT': 'Maximum holding duration must end by the frozen session exit cutoff.',
    'VALID_STOP': 'The tick-rounded stop premium must remain greater than zero.',
    'RISK_BUDGET': 'Planned stop loss, adverse slippage and estimated charges must fit risk_budget.',
    'CAPITAL': 'Premium plus estimated buy-side charges must fit the available paper balance.',
    'POSITIVE_NET_TARGET': 'Estimated target gain after round-trip charges must be positive.',
}


def reason(stage, code, status, *, side=None, observed=None, expected=None, message=None):
    return dict(stage=stage, code=code, status=status, side=side,
                message=message or MESSAGES.get(code, code.replace('_', ' ').capitalize() + '.'),
                observed=observed, expected=expected)


def rule_reasons(decision, response):
    diag = response.get('diagnostics') or {}
    rows = []
    for side, checks in diag.get('checks_by_direction', {}).items():
        for code, passed in checks.items():
            rows.append(reason('RULES', code, 'PASS' if passed else 'FAIL', side=side,
                               observed=diag.get('observed'), expected=diag.get('required')))
    # Preferred-side reasons include cooldown and no-candle guards. Do not treat
    # the intentionally rejected opposite side as the decision's failure stage.
    for code in decision.get('rejected_conditions', []) or (decision.get('reasons', []) if decision['signal'] == 'NO TRADE' else []):
        rows.append(reason('RULE_DECISION', code, 'FAIL', observed=decision,
                           expected={'active_until_before': diag.get('active_until_before')}))
    if not rows:
        for code in decision.get('accepted_conditions', []) or decision.get('reasons', []):
            rows.append(reason('RULE_DECISION', code, 'PASS', observed=decision))
    rows.append(reason('RULE_DECISION', 'FINAL_SIGNAL', 'INFO', observed=decision['signal'],
                       message='Shared rule engine returned ' + decision['signal'] + '.'))
    if decision['signal'] == 'NO TRADE':
        rows.append(reason('PAPER_ENTRY', 'NO_TRADE_ENTRY_BLOCKED', 'SKIPPED',
            message='NO TRADE cannot create a paper position. Read-only option diagnostics may still run.'))
    return rows


def update_reasons(status, data):
    rows = []
    report = data.get('readiness') or {}
    for code in report.get('rejected', []):
        rows.append(reason('ENTRY_DECISION', code, 'FAIL', observed=report,
                           expected=data.get('paper_settings')))
    if status == 'INTERRUPTED':
        rows.append(reason('PROCESSING', status, 'FAIL'))
    rows.append(reason('PAPER_EXIT' if status == 'CLOSED' else 'ENTRY_DECISION', status,
                       'PASS' if status in ('OPEN', 'CLOSED') else 'FAIL',
                       observed={k: data.get(k) for k in ('trade_id', 'exit_reason', 'net_pnl')},
                       message={'OPEN': 'Paper entry recorded; no broker order submitted.',
                                'CLOSED': 'Paper position closed; exit and net result recorded.'}.get(status)))
    return rows


def failure_stage(status, codes, last_stage):
    if status == 'INTERRUPTED': return 'PROCESSING'
    if 'DATA_OR_PROCESSING_ERROR' in codes: return last_stage or 'PROCESSING'
    if 'NO_AVAILABLE_EXPIRY' in codes: return 'EXPIRY_LOOKUP'
    if 'NO_ELIGIBLE_CONTRACT_OR_GREEKS' in codes: return 'CONTRACT_SELECTION'
    if 'NO_CONTRACT_PASSED_READINESS' in codes: return 'QUOTE_AND_RISK'
    return 'ENTRY_DECISION'
