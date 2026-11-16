import { useState } from 'react';

type Row = Record<string, any>;
const num = (v: unknown) => typeof v === 'number' ? v.toLocaleString('en-IN', { maximumFractionDigits: 3 }) : 'Not available';
const at = (v: string) => v ? new Date(v).toLocaleString('en-IN', { timeZone: 'Asia/Kolkata', hour12: false }) : 'Not recorded';

export default function OptionSnapshots({ detail }: { detail: Row }) {
  const [rows, setRows] = useState<Row[] | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [near, setNear] = useState(true);
  const state = detail.data?.option_diagnostics;
  async function load() {
    setBusy(true); setError('');
    try {
      const response = await fetch(`/api/decisions/${detail.id}/option-snapshots`);
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || data.detail || 'Unable to load saved option snapshots');
      setRows(data);
    } catch (e) { setError(e instanceof Error ? e.message : 'Unable to load snapshots'); }
    finally { setBusy(false); }
  }
  return <section className="diagnostic-snapshots">
    <h4>Recorded option chain &amp; premiums</h4>
    <p>Read-only diagnostics: {state?.status || 'Not recorded for this older decision'}. Captures are timestamped when fetched; they are not historical fills or a new CALL/PUT prediction.</p>
    {state && <p>Started: {at(state.started_at)} · Finished: {at(state.finished_at)}{state.error ? ` · ${state.error}` : ''}</p>}
    {!!detail.option_snapshots?.length && <button onClick={() => void load()} disabled={busy}>{busy ? 'Loading…' : 'Load saved option chain & premiums'} ({detail.option_snapshots.length})</button>}
    {error && <div role="alert" className="alert error">{error}</div>}
    {rows && <><label className="audit-only"><input type="checkbox" checked={near} onChange={e => setNear(e.target.checked)}/>Show nearby strikes only</label>
      {rows.map(snapshot => {
        const chain = snapshot.kind === 'OPTION_CHAIN' ? snapshot.data.response?.data : null;
        const limit = detail.data?.option_diagnostics?.reports?.[0]?.report?.selection_policy?.max_strike_distance_points ?? detail.session_snapshot?.paper?.max_strike_distance_points ?? 100;
        const entries = chain?.oc ? Object.entries(chain.oc).filter(([strike]) => !near || (typeof chain.last_price === 'number' && Math.abs(Number(strike) - chain.last_price) <= limit)).sort(([a], [b]) => Number(a) - Number(b)) : [];
        return <details key={snapshot.id} className="snapshot-record" open={snapshot.kind === 'OPTION_CHAIN'}><summary>{snapshot.kind.replaceAll('_', ' ')} · captured {at(snapshot.at)}</summary>
          {chain && <><p>Expiry {snapshot.data.expiry} · NIFTY {num(chain.last_price)} · premiums per unit, as received.</p>
            <div className="table-wrap"><table><thead><tr><th>Strike</th><th>CE LTP</th><th>CE bid / ask</th><th>CE IV / delta</th><th>PE LTP</th><th>PE bid / ask</th><th>PE IV / delta</th></tr></thead><tbody>{entries.map(([strike, pair]) => {
              const p = pair as Row;
              return <tr key={strike}><td>{strike}</td>{['ce', 'pe'].map(side => <OptionCells key={side} option={p[side] || {}}/>)}</tr>;
            })}</tbody></table>{!entries.length && <p>No strikes match this view; full broker response remains below.</p>}</div></>}
          {snapshot.kind === 'PREMIUM_QUOTES' && <div className="table-wrap"><table><thead><tr><th>Security ID</th><th>LTP</th><th>Bid / ask</th><th>Trade time · IST</th><th>Timestamp issue</th></tr></thead><tbody>{Object.entries(snapshot.data.quotes || {}).map(([sid, q]) => {
            const quote = q as Row;
            return <tr key={sid}><td>{sid}</td><td>{num(quote.ltp)}</td><td>{num(quote.bid)} / {num(quote.ask)}</td><td>{at(quote.trade_at)}</td><td>{quote.trade_time_error || (quote.trade_at ? 'None' : 'Unavailable')}</td></tr>;
          })}</tbody></table></div>}
          <details><summary>Full saved broker response</summary><pre>{JSON.stringify(snapshot.data, null, 2)}</pre></details>
        </details>;
      })}
    </>}
  </section>;
}

function OptionCells({ option }: { option: Row }) {
  return <><td>{num(option.last_price)}</td><td>{num(option.top_bid_price)} / {num(option.top_ask_price)}</td><td>{num(option.implied_volatility)} / {num(option.greeks?.delta)}</td></>;
}
