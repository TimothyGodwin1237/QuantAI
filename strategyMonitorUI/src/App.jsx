import { useEffect, useMemo, useState } from 'react';
import Header from './components/Header';
import OfflineControlPanel from './components/OfflineControlPanel';
import MetricsCards from './components/MetricsCards';
import ViewToggle from './components/ViewToggle';
import TableView from './components/TableView';
import ChartView from './components/ChartView';
import PipelineLog from './components/PipelineLog';
import PremiumSimulation from './components/PremiumSimulation';
import ErrorBoundary from './components/ErrorBoundary';
import { fetchHealth, fetchModels } from './services/api';
import { useCandleStream } from './hooks/useCandleStream';
import { marketTimestamp } from './services/marketTime';

export default function App() {
  const [mode, setMode] = useState('OFFLINE');
  const [premiumScenario, setPremiumScenario] = useState('stop_first');
  const [activeView, setActiveView] = useState('CHART');
  const [models, setModels] = useState([]), [modelId, setModelId] = useState('');
  const [modelError, setModelError] = useState(null);
  const refreshModels = () => fetchModels().then(({ models: available }) => {
    setModels(available); setModelError(null);
    setModelId(previous => available.some(m => m.id === previous) ? previous
      : available.find(m => !m.offline_only)?.id || available[0]?.id || '');
  }).catch(error => setModelError(error.message));
  useEffect(() => { refreshModels(); }, []);
  const [chartFocus, setChartFocus] = useState(null);
  const [fromDate, setFromDate] = useState('2024-08-08'), [toDate, setToDate] = useState('2024-08-12');
  const [speed, setSpeed] = useState(50), [dbCount, setDbCount] = useState(0);
  const stream = useCandleStream(mode);
  const { candles, status, connected, model, error, send } = stream;
  useEffect(() => { if (!candles.length) setChartFocus(null); }, [candles.length]);
  const showCandle = candle => {
    setChartFocus({ timestamp: candle.timestamp, request: Date.now() });
    setActiveView(view => view === 'SPLIT' ? 'SPLIT' : 'CHART');
  };
  useEffect(() => { fetchHealth().then(h => setDbCount(h.database?.candleCount || 0)).catch(() => { }); }, []);
  const summary = useMemo(() => {
    if (!candles.length) return null;
    const startPrice = candles[0].open, endPrice = candles.at(-1).close;
    const counts = { CALL: 0, PUT: 0, NO_TRADE: 0 };
    let highPrice = -Infinity, lowPrice = Infinity;
    for (const c of candles) { counts[c.ai_signal]++; highPrice = Math.max(highPrice, c.high); lowPrice = Math.min(lowPrice, c.low); }
    return {
      totalCandles: candles.length, callCount: counts.CALL, putCount: counts.PUT, noTradeCount: counts.NO_TRADE,
      startPrice, endPrice, highPrice, lowPrice, priceChange: endPrice - startPrice, priceChangePct: 100 * (endPrice / startPrice - 1)
    };
  }, [candles]);
  const exportCsv = () => {
    const keys = ['timestamp', 'open', 'high', 'low', 'close', 'volume', 'ai_signal', 'move_score', 'call_score', 'reason'];
    const csv = [keys.join(','), ...candles.map(c => keys.map(k => c[k] ?? '').join(','))].join('\n');
    const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv' }));
    const link = document.createElement('a'); link.href = url; link.download = `nifty_replay_${fromDate}_${toDate}.csv`; link.click(); URL.revokeObjectURL(url);
  };
  const last = candles.at(-1);
  return <div className="min-h-screen bg-[#080C14] text-slate-100">
    <Header mode={mode} setMode={setMode} apiOnline={connected} dbCandleCount={dbCount} />
    <main className={`${activeView === 'SPLIT' ? 'max-w-[1800px]' : 'max-w-7xl'} mx-auto p-4 lg:p-8`}>
      {error && <div role="alert" className="bg-rose-950 border border-rose-500 p-4 rounded-xl mb-4">{error}
        {!connected && <button className="ml-4 underline" onClick={stream.reconnect}>Reconnect</button>}</div>}
      {mode === 'OFFLINE' ? <OfflineControlPanel fromDate={fromDate} setFromDate={setFromDate} toDate={toDate} setToDate={setToDate}
        models={models} modelId={modelId} setModelId={setModelId} refreshModels={refreshModels} modelError={modelError}
        speed={speed} setSpeed={value => { setSpeed(value); if (connected) send({ action: 'speed', speed: value }); }} status={status} connected={connected} replay={stream.replay}
        onPlay={() => send({ action: 'play', from_date: fromDate, to_date: toDate, symbol: 'NIFTY', speed, model_id: modelId })}
        onPause={() => send({ action: 'pause' })} onReset={() => send({ action: 'reset' })} />
        : <div className="p-4 mb-4 bg-slate-900 rounded-xl">Live closed-candle stream | {connected ? 'Connected; waiting for broker adapter candles' : 'Disconnected'}</div>}
      <div className="mb-4 p-4 bg-gradient-to-r from-slate-900/90 via-slate-900/95 to-slate-950/90 border border-slate-800 rounded-xl shadow-lg flex flex-wrap gap-6 items-center" aria-live="polite">
        <strong>NIFTY {last ? last.close.toFixed(2) : '--'}</strong>
        <span>{last ? marketTimestamp(last.timestamp) : 'Waiting for first candle'}</span>
        <span className={last?.ai_signal === 'CALL' ? 'text-emerald-400' : last?.ai_signal === 'PUT' ? 'text-rose-400' : 'text-slate-400'}>{last?.ai_signal || 'NO_TRADE'}</span>
        <span className="text-slate-400">{last?.reason?.replaceAll('_', ' ')}</span>
      </div>
      <MetricsCards candles={candles} summary={summary} />
      {mode === 'OFFLINE' && <PremiumSimulation premium={stream.premium} scenario={premiumScenario} setScenario={setPremiumScenario} status={status} connected={connected}
        onCalculate={settings => send({action:'premium_simulation',settings})} onSelectCandle={showCandle} />}
      <PipelineLog key={mode} candles={candles} onSelectCandle={showCandle} />
      <ViewToggle activeView={activeView} setActiveView={setActiveView} candleCount={candles.length} onExportCsv={exportCsv} />
      <div className={activeView === 'SPLIT' ? 'grid min-[1400px]:grid-cols-[minmax(0,0.45fr)_minmax(0,0.55fr)] gap-5 items-start' : ''}>
        {activeView !== 'TABLE' && <div className="min-w-0"><ErrorBoundary title="Chart error"><ChartView candles={candles} focus={chartFocus} /></ErrorBoundary></div>}
        <div className={activeView === 'CHART' ? 'hidden' : 'min-w-0'}>
          <ErrorBoundary title="Table error"><TableView premiumResult={stream.premium?.result} premiumScenario={premiumScenario} candles={candles} aiModelMeta={model} onSelectCandle={showCandle} selectedTimestamp={chartFocus?.timestamp} compact={activeView === 'SPLIT'} /></ErrorBoundary>
        </div>
      </div>
    </main>
  </div>;
}
