import { useEffect, useRef, useState } from 'react';
import { Activity, ArrowDownRight, ArrowUpRight, Database, Download, Pause, Play, Radio, ShieldCheck, X } from 'lucide-react';
import Chart from './Chart';
import DecisionLog from './DecisionLog';

type Row = Record<string, any>;
const money = (v: unknown) => typeof v === 'number' ? v.toLocaleString('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 2 }) : '—';
const at = (v: string | undefined) => v ? new Date(v).toLocaleString('en-IN', { timeZone: 'Asia/Kolkata', hour12: false }) : '—';
const tone = (v: number | undefined) => v === undefined || v === 0 ? '' : v > 0 ? 'positive' : 'negative';

async function api(path: string, method = 'GET', body?: unknown) {
  const response = await fetch('/api' + path, { method, headers: { 'Content-Type': 'application/json' }, body: body === undefined ? undefined : JSON.stringify(body) });
  const data = await response.json();
  if (!response.ok) throw new Error(typeof data.error === 'string' ? data.error : JSON.stringify(data.detail || data.error || 'Request failed'));
  return data;
}

export default function App() {
  const [status, setStatus] = useState<Row>({ state: 'connecting' });
  const [connected, setConnected] = useState(false);
  const [candles, setCandles] = useState<Row[]>([]);
  const [signals, setSignals] = useState<Row[]>([]);
  const [trades, setTrades] = useState<Row[]>([]);
  const [events, setEvents] = useState<Row[]>([]);
  const [instruments, setInstruments] = useState<Row[]>([]);
  const [tab, setTab] = useState('Overview');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState('');
  const [details, setDetails] = useState<Row | null>(null);
  const [settings, setSettings] = useState<Row>({});
  const [notice, setNotice] = useState('');
  const [side, setSide] = useState('ALL');
  const [decisionRevision, setDecisionRevision] = useState(0);
  const mounted = useRef(true);

  async function refreshLedger() {
    const [s, t, e] = await Promise.all([api('/signals'), api('/trades'), api('/events')]);
    if (mounted.current) { setSignals(s); setTrades(t); setEvents(e); }
  }

  useEffect(() => {
    mounted.current = true;
    let ws: WebSocket | undefined;
    let retry: ReturnType<typeof setTimeout>;
    const open = () => {
      ws = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws/live`);
      ws.onopen = () => setConnected(true);
      ws.onmessage = event => {
        const { type, data } = JSON.parse(event.data);
        if (type === 'snapshot') { setStatus(data.status); setCandles(data.candles); setSignals(data.signals); setTrades(data.trades); setDecisionRevision(old => old + 1); }
        else if (type === 'status') setStatus(data);
        else if (type === 'candles') setCandles(data);
        else if (type === 'decision') setStatus(old => ({ ...old, last_decision: data }));
        else if (type === 'decision_log') setDecisionRevision(old => old + 1);
        else if (type === 'tick') setStatus(old => ({ ...old, [data.segment === 0 ? 'quote' : 'option_quote']: data }));
        else if (['signal', 'trade', 'readiness'].includes(type)) void refreshLedger().catch(e => setError(e.message));
      };
      ws.onclose = () => { setConnected(false); if (mounted.current) retry = setTimeout(open, 2500); };
      ws.onerror = () => ws?.close();
    };
    open();
    void api('/settings').then(setSettings).catch(e => setError(e.message));
    void api('/events').then(setEvents).catch(e => setError(e.message));
    return () => { mounted.current = false; clearTimeout(retry); ws?.close(); };
  }, []);

  async function action(name: string, work: () => Promise<any>) {
    setBusy(name); setError(''); setNotice('');
    try { const result = await work(); if (result?.message) setNotice(result.message); }
    catch (e) { setError(e instanceof Error ? e.message : 'Operation failed'); }
    finally { setBusy(''); }
  }

  const cfg = status.session?.snapshot?.rule;
  const activeRisk = status.effective_session_settings || status.session?.snapshot?.paper;
  const current = status.last_decision;
  const openTrade = status.open_trade;
  const closed = trades.filter(t => t.status === 'CLOSED');
  const pnl = closed.reduce((sum, t) => sum + t.net_pnl, 0);
  const list = signals.filter(s => side === 'ALL' || s.side === side);

  return <div className="app">
    <header className="topbar"><div className="brand-icon"><Activity/></div><div className="brand"><h1>NIFTY <span>Live Desk</span></h1><p>Rule-based signals · DhanHQ market data</p></div>
      <span className="paper-badge"><ShieldCheck size={15}/> PAPER ONLY</span><span className={`connection ${connected ? 'on' : ''}`}><i/>{connected ? 'Dashboard connected' : 'Reconnecting dashboard'}</span></header>
    <main>
      <div className="toolbar"><div><span className="eyebrow">SESSION CONTROL · IST</span><h2>A clear view of every decision.</h2><p>Live data. Simulated fills. No real broker orders.</p></div>
        <div className="actions"><button disabled={!!busy} onClick={() => action('instruments', async () => { await api('/instruments/fetch', 'POST'); setStatus(await api('/status')); })}><Download size={16}/>{busy === 'instruments' ? 'Fetching…' : 'Fetch instruments'}</button>
        <button disabled={!!busy} onClick={() => action('data check', () => api('/data/check', 'POST'))}><Radio size={16}/>{busy === 'data check' ? 'Checking…' : 'Check live data'}</button>
        <button className="primary" disabled={!!busy || status.enabled} onClick={() => action('start', async () => setStatus(await api('/start', 'POST')))}><Play size={16}/>Start paper engine</button>
        <button disabled={!!busy || !status.enabled} onClick={() => action('pause', async () => setStatus(await api('/pause', 'POST')))}><Pause size={16}/>Pause entries</button></div></div>
      {error && <div role="alert" className="alert error">{error}<button onClick={() => setError('')} aria-label="Dismiss error"><X size={15}/></button></div>}
      {notice && <div className="alert">{notice}</div>}
      <div className="engine-status"><Radio size={17}/><strong>{String(status.state).replaceAll('_', ' ')}</strong><span>{status.message}</span><small>{at(status.server_time)}</small></div>
      {status.position_warning && <div className="alert error">{status.position_warning}</div>}
      {status.diagnostics_warning && <div className="alert error">{status.diagnostics_warning}</div>}
      <div className="stats">
        <Metric title="NIFTY spot" value={money(status.quote?.ltp)} note={`Feed: ${status.feed || 'disconnected'}`}/>
        <Metric title="Paper balance" value={money(status.balance)} note="₹50,000 opening capital · realised results"/>
        <Metric title="Realised net P&L" value={money(pnl)} color={tone(pnl)} note={`${closed.length} closed paper trades (latest 200)`}/>
        <Metric title="Directional signals" value={String(signals.length)} note={`${signals.filter(s => s.side === 'CALL').length} CALL · ${signals.filter(s => s.side === 'PUT').length} PUT (latest 200)`}/>
      </div>
      <nav className="tabs">{['Overview', 'Decision Log', 'Signals', 'Paper trades', 'Instruments', 'Settings', 'Activity'].map(t => <button key={t} className={tab === t ? 'selected' : ''} onClick={() => {
        setTab(t);
        if (t === 'Instruments' && status.instruments?.id) void action('load instruments', async () => setInstruments(await api(`/instruments?fetch_id=${status.instruments.id}`)));
        if (t === 'Activity') void api('/events').then(setEvents).catch(e => setError(e.message));
      }}>{t}</button>)}</nav>
      {tab === 'Overview' && <>
        <div className="overview"><section className="panel chart-panel"><div className="panel-title"><h3>NIFTY · completed 1-minute candles</h3><span>All chart times in IST</span></div>
          {candles.length ? <Chart candles={candles as any} signals={signals}/> : <div className="empty chart-empty"><Activity size={32}/><h3>Waiting for completed market candles</h3><p>Start the paper engine during the regular session. Prices are never fabricated.</p></div>}
        </section><section className="panel decision"><span className="eyebrow">LATEST RULE DECISION</span><div className={`signal ${current?.signal === 'CALL' ? 'positive' : current?.signal === 'PUT' ? 'negative' : ''}`}>{current?.signal || 'WAITING'}</div>
          <p>{at(current?.as_of)}</p><dl><dt>EMA fast / slow</dt><dd>{current?.ema_fast?.toFixed(2) || '—'} / {current?.ema_slow?.toFixed(2) || '—'}</dd><dt>ADX / ATR</dt><dd>{current?.adx?.toFixed(2) || '—'} / {current?.atr?.toFixed(2) || '—'}</dd><dt>Rule configuration</dt><dd>{cfg ? `${cfg.name} · v${cfg.version}` : 'Frozen on session start'}</dd><dt>Instrument snapshot</dt><dd>{status.instruments?.isFetched ? `${status.instruments.row_count.toLocaleString()} rows · ${status.instruments.date}` : 'Not fetched today'}</dd></dl>
          <div className="reasons">{(current?.reasons || ['Waiting for eligible completed candle']).map((r: string) => <span key={r}>{r.replaceAll('_', ' ')}</span>)}</div><small>All decisions are saved. Open Decision Log for checks, missing criteria and paper outcomes.</small>
        </section></div>
        <section className="panel position"><div className="panel-title"><h3>Open paper position</h3>{openTrade && <button className="danger" disabled={!!busy} onClick={() => action('close', () => api('/paper/close', 'POST'))}>Close paper position</button>}</div>
          {openTrade ? <><div className="position-grid"><Metric title={`${openTrade.data.side} · ${openTrade.data.contract.strike}`} value={money(openTrade.data.entry)} note={`Expiry ${openTrade.data.contract.expiry} · ${openTrade.data.quantity} units`}/><Metric title="Latest bid / ask" value={`${money(status.option_quote?.bid)} / ${money(status.option_quote?.ask)}`} note="Exit uses a fresh bid with sufficient depth"/><Metric title="Target / stop" value={`${money(openTrade.data.target)} / ${money(openTrade.data.stop)}`} note={`Entry ${at(openTrade.data.entry_at)}`}/><Metric title="Unrealised gross P&L" value={money(status.unrealized_gross_pnl)} color={tone(status.unrealized_gross_pnl)} note="Fresh bid mark · before exit costs and slippage"/></div><button onClick={() => setDetails(openTrade)}>View readiness, Greeks and trade details</button></> : <div className="empty compact">No open paper position. New entries require every readiness check to pass.</div>}
        </section>
      </>}
      {tab === 'Signals' && <section className="panel"><div className="panel-title"><h3>CALL / PUT decision ledger</h3><select aria-label="Signal side" value={side} onChange={e => setSide(e.target.value)}><option value="ALL">All signals</option><option>CALL</option><option>PUT</option></select></div><div className="table-wrap"><table><thead><tr><th>Decision time · IST</th><th>Signal</th><th>NIFTY</th><th>Status</th><th>Readiness / rejection</th><th/></tr></thead><tbody>{list.map(s => <tr key={s.id}><td>{at(s.as_of)}</td><td className={s.side === 'CALL' ? 'positive' : 'negative'}>{s.side === 'CALL' ? <ArrowUpRight size={14}/> : <ArrowDownRight size={14}/>} {s.side}</td><td>{money(s.data.price)}</td><td><span className="tag">{s.status}</span></td><td>{s.data.readiness?.rejected?.join(', ') || (s.status === 'OPEN' || s.status === 'CLOSED' ? 'Passed' : 'Pending')}</td><td><button onClick={() => setDetails({ signal: s })}>Details</button></td></tr>)}</tbody></table>{!list.length && <div className="empty">No directional signals recorded.</div>}</div></section>}
      {tab === 'Paper trades' && <section className="panel"><div className="panel-title"><h3>Paper trade history</h3><span>Assumed fills · costs are estimates</span></div><div className="table-wrap"><table><thead><tr><th>Entry · IST</th><th>Contract</th><th>Units</th><th>Entry / exit</th><th>Status</th><th>Net P&L</th><th/></tr></thead><tbody>{trades.map(t => <tr key={t.id}><td>{at(t.data.entry_at)}</td><td className={t.data.side === 'CALL' ? 'positive' : 'negative'}>{t.data.side} {t.data.contract.strike}<small>{t.data.contract.expiry}</small></td><td>{t.data.quantity}</td><td>{money(t.data.entry)} / {money(t.data.exit)}</td><td>{t.data.exit_reason || t.status}</td><td className={tone(t.status === 'CLOSED' ? t.net_pnl : undefined)}>{t.status === 'CLOSED' ? money(t.net_pnl) : 'Open'}</td><td><button onClick={() => setDetails(t)}>View trade</button></td></tr>)}</tbody></table>{!trades.length && <div className="empty">No paper trades yet. A signal does not guarantee an entry.</div>}</div></section>}
      {tab === 'Instruments' && <section className="panel"><div className="panel-title"><h3><Database size={17}/> Daily instrument snapshot</h3><span>{status.instruments?.date || 'Not fetched'} · {status.instruments?.isFetched ? 'Complete' : 'Pending'}</span></div><p className="description">All fetched NSE_FNO rows are stored with a daily fetch foreign key. This view shows the first 100 NIFTY contracts. Refresh is idempotent for the day.</p><div className="table-wrap"><table><thead><tr><th>Security ID</th><th>Symbol</th><th>Side</th><th>Strike</th><th>Expiry</th><th>Lot size</th><th>Tick size</th></tr></thead><tbody>{instruments.map(i => <tr key={i.id}><td>{i.security_id}</td><td>{i.symbol}</td><td>{i.option_type}</td><td>{i.strike}</td><td>{i.expiry}</td><td>{i.lot_size}</td><td>{i.tick_size}</td></tr>)}</tbody></table>{!instruments.length && <div className="empty">Fetch today’s instrument list to inspect contracts.</div>}</div></section>}
      {tab === 'Settings' && <section className="panel"><div className="panel-title"><h3>Paper risk and execution settings</h3><span>Saved changes apply to the next new session</span></div><p className="description">Current session settings are frozen. Default entry is one lot, TP ₹10 and SL ₹5 per unit. Delta and spread limits are research settings, not proven performance filters. Fee rates are decimal fractions and remain simulation estimates.</p><form onSubmit={e => { e.preventDefault(); void action('settings', () => api('/settings', 'PUT', settings)); }}><div className="settings-grid">{Object.entries(settings).map(([key, value]) => <label key={key}>{key.replaceAll('_', ' ')}<input aria-label={key} type={key.endsWith('cutoff') ? 'time' : 'number'} step="any" required value={value} onChange={e => setSettings(old => ({ ...old, [key]: key.endsWith('cutoff') ? e.target.value : Number(e.target.value) }))}/>{activeRisk && <small>Session: {String(activeRisk[key])}</small>}</label>)}</div><button className="primary" disabled={!!busy}>Save next-session settings</button></form></section>}
      {tab === 'Activity' && <section className="panel"><div className="panel-title"><h3>Service activity</h3><span>Credentials are never returned to the browser</span></div>{events.map(e => <div className="event" key={e.id}><time>{at(e.at)}</time><span className="tag">{e.code}</span><p>{e.message}</p></div>)}{!events.length && <div className="empty">No service activity recorded.</div>}</section>}
      {tab === 'Decision Log' && <DecisionLog revision={decisionRevision}/>}
      {tab === 'Settings' && <div className="alert">Max strike distance points limits the strike’s distance from NIFTY (default 100 points). It is not a ₹100 option-premium limit. A legacy session uses the default for this new safeguard; its original snapshot stays unchanged. Saved edits apply to the next new session.</div>}
      <footer>Paper research only · Directional correctness does not establish option profitability · Broker execution endpoints are disabled.</footer>
    </main>
    {details && <div className="modal-backdrop" onClick={() => setDetails(null)}><section className="modal" role="dialog" aria-modal="true" aria-label="Paper trade details" onClick={e => e.stopPropagation()}><div className="panel-title"><h3>{details.signal ? 'Directional signal details' : 'Paper trade details'}</h3><button aria-label="Close details" onClick={() => setDetails(null)}><X size={20}/></button></div>
      {details.data && <><div className="stats"><Metric title="Gross P&L" value={money(details.data.gross_pnl)} color={tone(details.data.gross_pnl)}/><Metric title="Net P&L" value={money(details.data.net_pnl)} color={tone(details.data.net_pnl)}/><Metric title="Planned risk" value={money(details.data.planned_risk)}/></div><dl>{['side', 'quantity', 'entry', 'target', 'stop', 'exit', 'exit_reason', 'entry_at', 'exit_at', 'iv'].map(key => <div key={key}><dt>{key.replaceAll('_', ' ')}</dt><dd>{String(details.data[key] ?? '—')}</dd></div>)}</dl><h4>Greeks · provider estimates</h4><div className="greeks">{Object.entries(details.data.greeks || {}).map(([key, value]) => <span key={key}>{key}<b>{String(value)}</b></span>)}</div><h4>Readiness checks</h4><div className="checks">{Object.entries(details.data.checks || {}).map(([key, pass]) => <span className={pass ? 'positive' : 'negative'} key={key}>{pass ? '✓' : '×'} {key.replaceAll('_', ' ')}</span>)}</div><details><summary>Charges breakdown · {money(details.data.charges?.total)}</summary><pre>{JSON.stringify(details.data.charges || { note: 'Final charges available when the position closes.' }, null, 2)}</pre></details></>}
      <details open={!!details.signal}><summary>Recorded data and provenance</summary><pre>{JSON.stringify(details.signal || details.data, null, 2)}</pre></details>
    </section></div>}
  </div>;
}

function Metric({ title, value, note, color = '' }: { title: string; value: string; note?: string; color?: string }) {
  return <div className="metric"><span>{title}</span><strong className={color}>{value}</strong>{note && <small>{note}</small>}</div>;
}
