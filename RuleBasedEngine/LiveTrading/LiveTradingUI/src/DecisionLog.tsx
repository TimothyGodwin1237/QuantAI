import { useEffect, useState } from 'react';
import { RefreshCw, X } from 'lucide-react';
import './decision-log.css';
import DecisionFlow from './DecisionFlow';
import OptionSnapshots from './OptionSnapshots';

type Row = Record<string, any>;
const at = (v: string) => new Date(v).toLocaleString('en-IN', { timeZone: 'Asia/Kolkata', hour12: false });
const tone = (s: string) => s === 'CALL' ? 'positive' : s === 'PUT' ? 'negative' : 'neutral';
async function get(path: string) {
  const response = await fetch('/api/decisions' + path);
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || data.detail || 'Could not load decision log');
  return data;
}

export default function DecisionLog({ revision }: { revision: number }) {
  const [filters, setFilters] = useState({ signal: '', status: '', start: '', end: '', search: '' });
  const [offset, setOffset] = useState(0);
  const [page, setPage] = useState<Row>({ items: [], counts: {}, total: 0 });
  const [detail, setDetail] = useState<Row | null>(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const [opening, setOpening] = useState(false);
  const [failedOnly, setFailedOnly] = useState(false);
  useEffect(() => {
    let active = true;
    setLoading(true);
    const timer = setTimeout(() => {
      const query = new URLSearchParams({ limit: '50', offset: String(offset) });
      Object.entries(filters).forEach(([key, value]) => { if (value) query.set(key, value); });
      void get('?' + query).then(data => { if (active) { setPage(data); setError(''); } })
        .catch(e => { if (active) setError(e.message); }).finally(() => { if (active) setLoading(false); });
    }, 180);
    return () => { active = false; clearTimeout(timer); };
  }, [filters, offset, revision, refresh]);
  useEffect(() => {
    if (!detail?.id) return;
    let active = true;
    void get('/' + detail.id).then(data => { if (active) setDetail(data); }).catch(e => { if (active) setError(e.message); });
    return () => { active = false; };
  }, [revision, detail?.id, refresh]);
  useEffect(() => {
    if (!detail) return;
    const close = (e: KeyboardEvent) => { if (e.key === 'Escape') setDetail(null); };
    window.addEventListener('keydown', close);
    return () => window.removeEventListener('keydown', close);
  }, [!!detail]);
  const change = (key: string, value: string) => { setOffset(0); setFilters(old => ({ ...old, [key]: value })); };
  async function open(id: number) {
    setOpening(true);
    try { setDetail(await get('/' + id)); setFailedOnly(false); setError(''); }
    catch (e) { setError(e instanceof Error ? e.message : 'Could not load details'); }
    finally { setOpening(false); }
  }
  return <section className="panel decision-log">
    <div className="panel-title"><div><h3>Decision log · CALL / PUT / NO TRADE</h3><p>Every evaluated decision, entry check and paper outcome. Times in IST.</p></div>
      <button onClick={() => setRefresh(old => old + 1)} disabled={loading}><RefreshCw size={15}/>Refresh</button></div>
    <div className="log-filters">
      <label>Signal<select aria-label="Decision signal" value={filters.signal} onChange={e => change('signal', e.target.value)}><option value="">All decisions</option><option>CALL</option><option>PUT</option><option>NO TRADE</option></select></label>
      <label>Status<select aria-label="Decision status" value={filters.status} onChange={e => change('status', e.target.value)}><option value="">All statuses</option>{['NO_TRADE', 'PENDING', 'REJECTED', 'OPEN', 'CLOSED', 'ERROR', 'INTERRUPTED'].map(s => <option key={s}>{s}</option>)}</select></label>
      <label>From · IST<input aria-label="Decision from date" type="date" value={filters.start} onChange={e => change('start', e.target.value)}/></label>
      <label>To · IST<input aria-label="Decision to date" type="date" value={filters.end} onChange={e => change('end', e.target.value)}/></label>
      <label className="log-search">Find a reason<input aria-label="Search decision reasons" placeholder="ADX, pullback, stale, spread…" value={filters.search} onChange={e => change('search', e.target.value)}/></label>
    </div>
    <div className="log-totals"><strong>{page.total.toLocaleString()} matching records</strong>{['CALL', 'PUT', 'NO TRADE'].map(s => <span key={s} className={tone(s)}>{s} <b>{page.counts[s] || 0}</b></span>)}<small>{loading ? 'Updating…' : 'Live updates enabled'}</small></div>
    {error && <div role="alert" className="alert error">{error}</div>}
    <div className="table-wrap"><table><thead><tr><th>Decision time · IST</th><th>Signal</th><th>Status</th><th>Failed / blocked step</th><th>Summary</th><th/></tr></thead><tbody>{page.items.map((row: Row) => <tr key={row.id}>
      <td>{at(row.as_of)}<small>#{row.id} · {row.kind === 'RULE' ? 'Rule evaluation' : 'Entry blocked · rule not evaluated'}</small></td>
      <td><span className={`tag ${tone(row.signal)}`}>{row.signal}</span></td><td>{row.status}</td><td>{row.failed_stage?.replaceAll('_', ' ') || '—'}</td>
      <td className="log-summary">{row.summary.replaceAll('_', ' ')}</td><td><button disabled={opening} onClick={() => void open(row.id)}>Inspect reasons</button></td>
    </tr>)}</tbody></table>{!page.items.length && !loading && <div className="empty">No decisions match these filters. New records appear while the engine evaluates completed candles.</div>}</div>
    <div className="log-pagination"><span>{page.total ? offset + 1 : 0}–{Math.min(offset + 50, page.total)} of {page.total}</span><button disabled={offset === 0 || loading} onClick={() => setOffset(old => Math.max(0, old - 50))}>Previous</button><button disabled={offset + 50 >= page.total || loading} onClick={() => setOffset(old => old + 50)}>Next</button></div>
    {detail && <div className="modal-backdrop" onClick={() => setDetail(null)}><section className="modal audit-modal" role="dialog" aria-modal="true" aria-label="Decision reasons" onClick={e => e.stopPropagation()}>
      <div className="panel-title"><div><span className={`tag ${tone(detail.signal)}`}>{detail.signal}</span><h3>Decision #{detail.id} · {at(detail.as_of)}</h3><p>{detail.status} · {detail.summary.replaceAll('_', ' ')}</p></div><button autoFocus aria-label="Close decision reasons" onClick={() => setDetail(null)}><X size={20}/></button></div>
      <div className="audit-notice">Checks are evaluated for both directions. A failed opposite-side check does not itself block the selected direction. SKIPPED means that step was never attempted.</div>
      <label className="audit-only"><input type="checkbox" checked={failedOnly} onChange={e => setFailedOnly(e.target.checked)}/>Show failed checks only</label>
      <DecisionFlow key={detail.id} detail={detail} failedOnly={failedOnly}/>
      <OptionSnapshots key={`${detail.id}-${detail.data?.option_diagnostics?.status}`} detail={detail}/>
      <details><summary>Original response, frozen configuration and paper trade</summary><pre>{JSON.stringify({ data: detail.data, configuration: detail.session_snapshot, trade: detail.trade }, null, 2)}</pre></details>
    </section></div>}
  </section>;
}
