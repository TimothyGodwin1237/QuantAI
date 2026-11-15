import {useEffect,useRef,useState} from 'react';
import {Database,Download,Save,Check,RotateCcw} from 'lucide-react';
import {api} from './api';
import {Configuration,DEFAULTS,Rules,time} from './types';

interface Props {configs:Configuration[];refresh:()=>Promise<void>;onSelected:(id:string)=>void;error:(message:string)=>void}
export function ConfigurationPanel({configs,refresh,onSelected,error}:Props){
 const [selected,setSelected]=useState('');const [name,setName]=useState('');const [form,setForm]=useState<Rules>({...DEFAULTS});
 const initialized=useRef(false);
 const [version,setVersion]=useState<number>();const [fetched,setFetched]=useState<string>();const [sync,setSync]=useState('Not fetched');const [busy,setBusy]=useState(false);
 const load=(c:Configuration)=>{setSelected(c.id);setName(c.name);setForm({...DEFAULTS,...c.parameters});setVersion(c.version);onSelected(c.id)};
 useEffect(()=>{if(!initialized.current&&configs.length){initialized.current=true;load(configs.find(c=>c.active)||configs[0])}},[configs]);
 useEffect(()=>{api<{synchronized:boolean;cached:{fetched_at:string}|null}>('/config/cache').then(r=>{setSync(r.synchronized?'Synchronized':r.cached?'Fetch required':'Not fetched');if(r.cached)setFetched(r.cached.fetched_at)}).catch(e=>error((e as Error).message))},[]);
 async function action(work:()=>Promise<void>){setBusy(true);try{await work()}catch(e){error((e as Error).message)}finally{setBusy(false)}}
 function choose(id:string){initialized.current=true;const c=configs.find(x=>x.id===id);if(c)load(c);else{setSelected('');setName('New configuration');setVersion(undefined);setForm({...DEFAULTS})}}
 function update<K extends keyof Rules>(key:K,value:Rules[K]){setForm(x=>({...x,[key]:value}))}
 return <section className="panel"><div className="section-title"><div><Database size={18}/><h2>Configuration</h2></div><span className="pill">DATABASE SOURCE OF TRUTH</span></div>
 <div className="form-grid"><label>Saved configuration<select aria-label="Saved configuration" value={selected} onChange={e=>choose(e.target.value)}><option value="">＋ New configuration</option>{configs.map(c=><option key={c.id} value={c.id}>{c.name} · v{c.version}{c.active?` · active v${c.active_version??c.version}`:''}</option>)}</select></label>
 <label>Configuration name<input aria-label="Configuration name" value={name} onChange={e=>setName(e.target.value)}/></label>
 <label>Prediction horizon<select aria-label="Prediction horizon" value={form.prediction_horizon_minutes} onChange={e=>update('prediction_horizon_minutes',Number(e.target.value))}>{[1,3,5,10,15,30].map(x=><option value={x} key={x}>{x} minutes</option>)}</select></label>
 {(['ema_fast','ema_slow','adx_period','adx_threshold'] as const).map(k=><label key={k}>{k.replaceAll('_',' ')}<input aria-label={k} type="number" min="0" value={form[k]} onChange={e=>update(k,Number(e.target.value))}/></label>)}</div>
 <div className="form-grid"><label>Strategy<input aria-label="Strategy" value="V2 / A5" readOnly/></label>
 <label>Entry timeframe<select aria-label="Entry timeframe" value={form.entry_timeframe} onChange={e=>update('entry_timeframe',e.target.value)}>{['1m','3m','5m','10m','15m','30m'].map(x=><option key={x}>{x}</option>)}</select></label>
 <label>Higher timeframe<select aria-label="Higher timeframe" value={form.higher_tf_timeframe} onChange={e=>update('higher_tf_timeframe',e.target.value)}>{['1m','3m','5m','10m','15m','30m'].map(x=><option key={x}>{x}</option>)}</select></label>
 <label>ATR period<input aria-label="ATR period" type="number" min="2" max="100" value={form.atr_period} onChange={e=>update('atr_period',Number(e.target.value))}/></label>
 <label>Maximum EMA distance / ATR<input aria-label="Maximum EMA distance ATR" type="number" min="0.01" max="10" step="0.05" value={form.max_ema_distance_atr} onChange={e=>update('max_ema_distance_atr',Number(e.target.value))}/></label></div>
 <div className="filters"><label><input type="checkbox" checked={form.allow_overlapping_predictions} onChange={e=>update('allow_overlapping_predictions',e.target.checked)}/>Allow overlapping predictions</label></div>
 <p className="hint">V2 / A5: EMA trend, ADX strength, completed higher-timeframe confirmation, pullback recovery and ATR extension filtering are always enabled. Entry timeframe, higher timeframe and horizon remain independent. Historical results do not establish live profitability.</p>
 <div className="toolbar"><button className="primary" disabled={busy} onClick={()=>action(async()=>{const r=await api<{configuration:Configuration;fetched_at:string}>('/config/fetch','POST');load(r.configuration);setFetched(r.fetched_at);setSync('Synchronized');await refresh()})}><Download size={15}/>Fetch Config</button>
 <button disabled={busy} onClick={()=>action(async()=>{const r=await api<Configuration>(selected?`/configs/${selected}`:'/configs',selected?'PUT':'POST',{name,parameters:form,...(selected?{expected_version:version}:{})});load(r);setSync('Fetch required');await refresh()})}><Save size={15}/>Save Config</button>
 <button disabled={busy||!selected} onClick={()=>action(async()=>{await api(`/configs/${selected}/activate`,'POST');setSync('Fetch required');await refresh()})}><Check size={15}/>Activate Config</button>
 <button disabled={busy} onClick={()=>choose(selected)}><RotateCcw size={15}/>Reset Form</button></div>
 <div className="config-status"><span>Active: {configs.find(c=>c.active)?.name||'—'} · v{configs.find(c=>c.active)?.active_version??configs.find(c=>c.active)?.version??'—'} · Form v{version??'new'}</span><span>Python cache: {sync}</span><span>Last fetched: {time(fetched)}</span></div>
 <p className="hint">Save creates a version without activating it. Activate selects the latest saved version. Fetch loads the active database version into Python and its local JSON cache. Backtests fetch their selected saved database version.</p></section>
}
