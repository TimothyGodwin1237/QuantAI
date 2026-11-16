import { useRef, type ReactNode } from 'react';
import { ArrowDown, GitBranch } from 'lucide-react';
import './decision-flow.css';

type Row = Record<string, any>;
type Value = [string, unknown];
const title = (v: string) => v.replaceAll('_', ' ');
const time = (v: unknown) => typeof v === 'string' && !Number.isNaN(Date.parse(v))
  ? new Date(v).toLocaleString('en-IN', { timeZone: 'Asia/Kolkata', hour12: false }) + ' IST' : 'Not recorded';
function display(v: unknown): string {
  if (v == null) return 'Not recorded';
  if (typeof v === 'boolean') return v ? 'Yes' : 'No';
  if (typeof v === 'number') return v.toLocaleString('en-IN', { maximumFractionDigits: 6 });
  if (typeof v === 'object') return JSON.stringify(v);
  return String(v);
}
function Values({ items }: { items: Value[] }) {
  return <dl className="flow-values">{items.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{display(value)}</dd></div>)}</dl>;
}
function Node({ label, badge, state = 'info', children }: { label: string; badge?: string; state?: string; children: ReactNode }) {
  return <details className={`flow-node flow-${state.toLowerCase()}`} data-flow-node open>
    <summary><span className="flow-node-title">{label}</span>{badge && <span className={`audit-status ${state.toLowerCase()}`}>{badge}</span>}</summary>
    <div className="flow-node-body">{children}</div>
  </details>;
}
function Connector({ label }: { label?: string }) {
  return <div className="flow-connector" aria-hidden="true"><ArrowDown size={17}/>{label && <span>{label}</span>}</div>;
}

// Presentation only: verdicts always come from persisted checks. These helpers
// select readable source values/criteria, never re-run rules or infer a pass.
function evidence(reason: Row, detail: Row): { input: Value[]; required: string } {
  const diag = detail.data?.response?.diagnostics || {};
  const decision = detail.data?.decision || {};
  const obs = typeof reason.observed === 'object' && reason.observed ? reason.observed : {};
  const row = { ...diag.observed, ...decision, ...obs };
  const cfg = { ...detail.session_snapshot?.rule?.parameters, ...diag.required, ...reason.expected };
  const settings = { ...detail.session_snapshot?.paper, ...reason.expected };
  const report = obs.report || obs;
  const quote = obs.quote || {};
  const option = obs.greeks || {};
  const greeks = option.greeks || option;
  const side = reason.side || (detail.signal !== 'NO TRADE' ? detail.signal : null);
  const bullish = side === 'CALL';
  const name = side || 'Selected direction';
  switch (reason.code) {
    case 'COMPLETE_ENTRY_CANDLE': return { input: [['Completed candle', row.complete], ['Missing minutes', row.missing_minutes], ['Candle close', time(row.as_of)]], required: 'Complete candle = Yes; missing minutes = 0.' };
    case 'HORIZON_INSIDE_SESSION': return { input: [['Signal time', time(row.as_of)], ['Target time', time(row.target_timestamp)], ['Horizon (minutes)', cfg.prediction_horizon_minutes]], required: 'Target time must be at or before 15:30 IST in the same session.' };
    case 'ENTRY_INDICATORS_READY': return { input: [['EMA fast', row.ema_fast], ['EMA slow', row.ema_slow], ['ADX', row.adx]], required: 'All three indicators must be available and finite after warm-up.' };
    case 'PRICE_VS_FAST_EMA': return { input: [['Close', row.close], ['EMA fast', row.ema_fast]], required: side ? `${name}: close ${bullish ? '>' : '<'} fast EMA.` : 'CALL: close > fast EMA. PUT: close < fast EMA.' };
    case 'ENTRY_EMA_TREND': return { input: [['EMA fast', row.ema_fast], ['EMA slow', row.ema_slow]], required: side ? `${name}: fast EMA ${bullish ? '>' : '<'} slow EMA.` : 'CALL: fast EMA > slow EMA. PUT: fast EMA < slow EMA.' };
    case 'ADX_STRENGTH': return { input: [['ADX', row.adx]], required: `ADX > ${display(cfg.adx_threshold)} (strictly greater).` };
    case 'COMPLETED_HIGHER_TREND': return { input: [['Higher timeframe', cfg.higher_tf_timeframe], ['Higher candle close', time(row.higher_as_of)], ['Complete', row.higher_complete], ['Higher price', row.higher_close], ['Higher EMA fast', row.higher_ema_fast], ['Higher EMA slow', row.higher_ema_slow]], required: `Only a completed higher candle. ${side ? `${name}: fast EMA and close must both be ${bullish ? 'above' : 'below'} slow EMA.` : 'CALL: fast EMA and close above slow EMA. PUT: both below.'}` };
    case 'PULLBACK_RECOVERY': return { input: [['Open', row.open], ['High', row.high], ['Low', row.low], ['Close', row.close], ['EMA fast', row.ema_fast]], required: side ? bullish ? 'CALL: low ≤ fast EMA, close > fast EMA, close > open.' : 'PUT: high ≥ fast EMA, close < fast EMA, close < open.' : 'CALL: low ≤ fast EMA, close > fast EMA and open. PUT: high ≥ fast EMA, close < fast EMA and open.' };
    case 'ATR_EXTENSION': return { input: [['Close', row.close], ['EMA fast', row.ema_fast], ['ATR', row.atr]], required: `ATR > 0; 0 ≤ ${side ? bullish ? 'close − fast EMA' : 'fast EMA − close' : 'signed distance from fast EMA'} ≤ ${display(cfg.max_ema_distance_atr)} × ATR.` };
    case 'OVERLAPPING_PREDICTION': return { input: [['Decision time', time(row.as_of)], ['Previous prediction active until', time(reason.expected?.active_until_before || diag.active_until_before)]], required: 'With overlap disabled, decision time must be at or after the previous prediction ends.' };
    case 'FINAL_SIGNAL': return { input: [['Rule output', reason.observed]], required: 'Exactly one qualifying direction and every rule guard passed; otherwise NO TRADE.' };
    case 'DELTA_RANGE': return { input: [['Delta', greeks.delta]], required: `${display(settings.delta_min)} ≤ absolute delta ≤ ${display(settings.delta_max)}.` };
    case 'STRIKE_DISTANCE': return { input: [['Strike', obs.strike], ['NIFTY reference', report.selection_policy?.reference_price], ['Distance (points)', report.strike_distance_points], ['Reference source', report.selection_policy?.reference_source]], required: `Absolute strike distance ≤ ${display(settings.max_strike_distance_points)} NIFTY points. Never search distant strikes to replace an ineligible nearby contract.` };
    case 'QUOTE_MATCHES_CONTRACT': return { input: [['Selected security ID', obs.security_id], ['Quote security ID', quote.security_id]], required: 'Quote security ID must equal the selected option’s security ID.' };
    case 'DELTA_SIDE': return { input: [['Signal / hypothetical side', obs.hypothetical_side || detail.signal], ['Actual rule signal', detail.signal], ['Delta', greeks.delta]], required: 'CALL: delta > 0. PUT: delta < 0.' };
    case 'VALID_IV': return { input: [['Implied volatility', option.implied_volatility]], required: 'Finite IV, 0 < IV < 500.' };
    case 'VALID_GREEKS': return { input: Object.entries(greeks) as Value[], required: 'Finite delta, gamma, theta and vega; gamma and vega ≥ 0.' };
    case 'SPREAD_LIMIT': return { input: [['Bid', quote.bid], ['Ask', quote.ask]], required: `Ask − bid ≤ ₹${display(settings.max_spread)}.` };
    case 'VALID_BID_ASK': return { input: [['Bid', quote.bid], ['Ask', quote.ask]], required: 'Finite positive bid and ask, with ask ≥ bid.' };
    case 'ASK_DEPTH': case 'BID_DEPTH': return { input: [['Displayed quantity', reason.code === 'ASK_DEPTH' ? quote.ask_quantity : quote.bid_quantity], ['Required units', report.quantity]], required: 'Displayed quantity must cover the entire paper quantity.' };
    case 'CAPITAL': return { input: [['Premium + buy costs', report.capital_required], ['Available balance', report.available_balance]], required: 'Capital required ≤ available paper balance.' };
    case 'RISK_BUDGET': return { input: [['Planned risk incl. costs', report.planned_risk]], required: `Planned risk ≤ ₹${display(settings.risk_budget)}.` };
    case 'VALID_STOP': return { input: [['Stop premium', report.stop]], required: 'Tick-rounded stop premium > 0.' };
    case 'POSITIVE_NET_TARGET': return { input: [['Net target estimate', report.net_target_estimate]], required: 'Estimated target gain after round-trip charges > 0.' };
    case 'FRESH_RECEIVED_AT': case 'FRESH_TRADE_AT': return { input: [['Quote received', time(quote.received_at)], ['Last trade · normalized', time(quote.trade_at)], ['Checked at', time(report.evaluated_at || obs.checked_at)], ['Age (seconds)', reason.code === 'FRESH_RECEIVED_AT' ? report.quote_timing?.received_age_seconds : report.quote_timing?.trade_age_seconds], ['Original broker timestamp', quote.trade_at_raw], ['Source encoding', quote.trade_time_encoding], ['Timestamp parsing issue', quote.trade_time_error === null ? 'None' : quote.trade_time_error]], required: `Relevant quote age must be between 0 and ${display(settings.quote_max_age_seconds)} seconds. Missing, invalid and future-dated timestamps must fail.` };
    case 'FRESH_SIGNAL': return { input: [['Signal time', time(decision.as_of)], ['Checked at', time(report.evaluated_at || obs.checked_at)]], required: `Signal age must be between 0 and ${display(settings.signal_max_age_seconds)} seconds.` };
    case 'FRESH_GREEKS': return { input: [['Chain received', time(report.greeks_received_at)], ['Checked at', time(report.evaluated_at || obs.checked_at)]], required: `Response age must be between 0 and ${display(settings.max_greek_age_seconds)} seconds.` };
    case 'ENTRY_WINDOW': return { input: [['Checked at', time(report.evaluated_at || obs.checked_at)]], required: `Weekday, 09:15 IST ≤ entry time < ${display(settings.entry_cutoff)} IST.` };
    case 'HORIZON_BEFORE_EXIT': return { input: [['Checked at', time(report.evaluated_at || obs.checked_at)], ['Maximum hold (minutes)', settings.max_hold_minutes]], required: `Holding period must finish by ${display(settings.exit_cutoff)} IST.` };
    case 'EXPIRY_SELECTED': return { input: [['Available expiries', obs.available], ['Selected expiry', obs.selected]], required: 'Nearest available unexpired expiry.' };
    case 'CONTRACT_SCREENING': return { input: [['Expiry', obs.expiry], ['NIFTY reference', obs.selection_policy?.reference_price], ['Reference source', obs.selection_policy?.reference_source], ['Selection version', obs.selection_policy?.version], ['Strikes examined', obs.contracts?.length], ['Rejected by filter', obs.rejected_by_filter]], required: `${obs.selection_policy ? `First restrict absolute strike distance to ${display(obs.selection_policy.max_strike_distance_points)} NIFTY points. ` : ''}Matching instrument/strike, valid lot/tick, finite IV/Greeks, correct delta sign, |delta| between ${display(settings.delta_min)} and ${display(settings.delta_max)}. Per-strike results are in the recorded evidence.` };
    case 'CLOSED': return { input: [['Trade ID', obs.trade_id], ['Exit reason', obs.exit_reason], ['Net P&L', obs.net_pnl]], required: 'Record the observed paper exit and estimated costs; there is no guaranteed P&L.' };
    default: return { input: Object.entries(obs).filter(([key]) => !['contracts', 'candidates'].includes(key)).slice(0, 6) as Value[], required: reason.status === 'SKIPPED' ? 'No output expected: this stage was not reached.' : reason.message || 'Exact criteria were not recorded for this historical record.' };
  }
}

function Check({ reason, detail }: { reason: Row; detail: Row }) {
  const facts = evidence(reason, detail);
  return <details className={`flow-check audit-reason check-${String(reason.status).toLowerCase()}`} data-flow-node open={reason.status === 'FAIL'}>
    <summary className="flow-check-heading"><strong>{title(reason.code)}</strong><span className={`audit-status ${String(reason.status).toLowerCase()}`}>{reason.status}</span></summary>
    <div className="flow-check-body">
    <p>{reason.message}</p>
    <div className="flow-io"><section><h5>Input values</h5>{facts.input.length ? <Values items={facts.input}/> : <p>Not recorded for this step.</p>}</section>
      <section className="flow-actual"><h5>Actual output</h5><strong className={reason.status === 'FAIL' ? 'negative' : reason.status === 'PASS' ? 'positive' : ''}>{reason.status === 'PASS' ? 'PASS · criterion met' : reason.status === 'FAIL' ? 'FAIL · criterion not met / step failed' : reason.status === 'SKIPPED' ? 'SKIPPED · not executed' : reason.code === 'FINAL_SIGNAL' ? display(reason.observed) : 'Recorded event'}</strong><small>{time(reason.at)}</small></section>
      <section><h5>Expected output / criteria</h5><strong>{['PASS', 'FAIL'].includes(reason.status) ? 'PASS required' : reason.status === 'SKIPPED' ? 'No evaluation' : 'Recorded lifecycle event'}</strong><p>{facts.required}</p></section></div>
    {(reason.observed != null || reason.expected != null) && <details className="flow-evidence"><summary>Full recorded input and requirements</summary><div className="audit-values"><div><h5>Recorded input / actual values</h5><pre>{JSON.stringify(reason.observed, null, 2)}</pre></div><div><h5>Recorded requirements</h5><pre>{JSON.stringify(reason.expected, null, 2)}</pre></div></div></details>}
    </div>
  </details>;
}

export default function DecisionFlow({ detail, failedOnly }: { detail: Row; failedOnly: boolean }) {
  const tree = useRef<HTMLDivElement>(null);
  const reasons: Row[] = detail.reasons || [];
  const visible = (r: Row) => !failedOnly || r.status === 'FAIL';
  const ruleReasons = reasons.filter(r => r.stage === 'RULES');
  const ruleOutput = reasons.filter(r => r.stage === 'RULE_DECISION');
  // Preserve recorded lifecycle order, including repeated stages/attempts.
  const stages: { stage: string; side?: string; reasons: Row[] }[] = [];
  reasons.filter(r => !['RULES', 'RULE_DECISION'].includes(r.stage)).forEach(r => {
    const last = stages.at(-1);
    if (last && last.stage === r.stage && last.side === r.side) last.reasons.push(r);
    else stages.push({ stage: r.stage, side: r.side, reasons: [r] });
  });
  const input = detail.data?.decision || {};
  const observed = detail.data?.response?.diagnostics?.observed || {};
  const cfg = detail.data?.response?.diagnostics?.required || detail.session_snapshot?.rule?.parameters || {};
  const adjust = (open: boolean) => tree.current?.querySelectorAll<HTMLDetailsElement>('details[data-flow-node]').forEach(node => { node.open = open; });
  return <div className="decision-flow" ref={tree} aria-label="Decision flowchart">
    <div className="flow-tools"><span><GitBranch size={17}/> Recorded execution flow</span><button onClick={() => adjust(false)}>Collapse all steps</button><button onClick={() => adjust(true)}>Expand all steps</button></div>
    <Node label="1 · Market input" badge="INPUT">
      <Values items={[["Decision time", time(detail.as_of)], ['Entry timeframe', input.candle_timeframe || cfg.candle_timeframe], ['Open', input.open ?? observed.open], ['High', input.high ?? observed.high], ['Low', input.low ?? observed.low], ['Close / NIFTY', input.price ?? input.close ?? observed.close], ['Volume', input.volume ?? observed.volume], ['Horizon (minutes)', input.prediction_horizon_minutes ?? cfg.prediction_horizon_minutes], ['Configuration', detail.session_snapshot?.rule ? `${detail.session_snapshot.rule.name || detail.session_snapshot.rule.id || 'Frozen configuration'} · v${detail.session_snapshot.rule.version ?? 'not recorded'}` : null]]}/>
      <p className="flow-caption">These are recorded values at evaluation time. Missing historical fields remain “Not recorded”.</p>
    </Node>
    <Connector label={ruleReasons.length ? 'Evaluate both directional branches' : 'Continue to recorded checks'}/>
    {ruleReasons.length > 0 && <><div className="flow-branches" aria-label="Parallel CALL and PUT checks">{['CALL', 'PUT'].map(side => {
      const all = ruleReasons.filter(r => r.side === side);
      const rows = all.filter(visible);
      return <div className="flow-branch" key={side}><Node label={`${side} branch`} badge={`${all.filter(r => r.status === 'FAIL').length} failed checks`} state={all.some(r => r.status === 'FAIL') ? 'fail' : all.length ? 'pass' : 'info'}>
        <p className="flow-caption">{side === 'CALL' ? 'Can price qualify for an upward signal?' : 'Can price qualify for a downward signal?'}</p>
        {rows.map(r => <Check key={r.id} reason={r} detail={detail}/>)}
        {!rows.length && <p className="flow-caption">{all.length ? 'No failed checks in this branch.' : 'Branch checks were not recorded.'}</p>}
      </Node></div>;
    })}</div><Connector label="Combine branches and apply rule guards"/></>}
    {ruleOutput.some(visible) && <><Node label="2 · Rule decision / cooldown" badge={detail.signal}>
      {ruleOutput.filter(visible).map(r => <Check key={r.id} reason={r} detail={detail}/>)}
    </Node><Connector label={detail.signal === 'NO TRADE' ? detail.data?.option_diagnostics ? 'NO TRADE → read-only CE / PE diagnostics → entry blocked' : 'NO TRADE → downstream entry steps skipped' : `${detail.signal} → option eligibility and paper execution`}/></>}
    {detail.kind !== 'RULE' && <p className="flow-blocked">Rule evaluation was not performed. This NO TRADE record represents a blocked pipeline, not a strategy prediction.</p>}
    {stages.map((stage, index) => stage.reasons.some(visible) && <div key={`${stage.stage}-${index}`} className="flow-step">
      <Node label={`${title(stage.stage)}${stage.side ? ` · ${stage.side}${stage.stage.startsWith('DIAGNOSTIC_') ? ' hypothetical only' : ''}` : ''}`} badge={stage.reasons.every(r => r.status === 'SKIPPED') ? 'SKIPPED' : `${stage.reasons.length} recorded checks/events`} state={stage.reasons.every(r => r.status === 'SKIPPED') ? 'skipped' : 'info'}>
        {stage.reasons.filter(visible).map(r => <Check key={r.id} reason={r} detail={detail}/>)}
      </Node><Connector/>
    </div>)}
    <Node label="Final recorded output" badge={detail.signal} state={detail.status === 'REJECTED' || detail.status === 'ERROR' ? 'fail' : 'info'}>
      <div className="flow-io"><section><h5>Actual output</h5><strong className={detail.signal === 'CALL' ? 'positive' : detail.signal === 'PUT' ? 'negative' : ''}>{detail.signal}</strong><p>Paper status: {title(detail.status)}</p></section>
        <section><h5>Expected behavior</h5><p>A directional signal requires one qualified branch and all rule guards. A paper entry additionally requires every execution check to pass. Otherwise wait or reject.</p></section></div>
      <Values items={[["Recorded reason", title(detail.summary || '')], ['Failed / blocked stage', detail.failed_stage ? title(detail.failed_stage) : 'No failure stage recorded']]}/>
    </Node>
  </div>;
}
