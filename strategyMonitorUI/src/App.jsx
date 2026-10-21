import React, { useState, useEffect } from 'react';
import Header from './components/Header';
import OnlineView from './components/OnlineView';
import OfflineControlPanel from './components/OfflineControlPanel';
import MetricsCards from './components/MetricsCards';
import ViewToggle from './components/ViewToggle';
import TableView from './components/TableView';
import ChartView from './components/ChartView';
import ErrorBoundary from './components/ErrorBoundary';
import { fetchHistoricalCandles, fetchDateBounds, fetchHealth } from './services/api';
import { AlertCircle, CheckCircle2, RefreshCw } from 'lucide-react';

export default function App() {
  // Engine Mode: 'OFFLINE' by default for testing
  const [mode, setMode] = useState('OFFLINE');

  // View state: 'CHART' or 'TABLE' or 'SPLIT'
  const [activeView, setActiveView] = useState('CHART');

  // Date inputs: defaults to rich active signals window (Aug 8 - 12, 2024)
  const [fromDate, setFromDate] = useState('2024-08-08');
  const [toDate, setToDate] = useState('2024-08-12');
  const [symbol, setSymbol] = useState('NIFTY');

  // Backend state
  const [apiOnline, setApiOnline] = useState(false);
  const [dbCandleCount, setDbCandleCount] = useState(0);
  const [presets, setPresets] = useState([]);
  const [dateRangeBounds, setDateRangeBounds] = useState(null);

  // Candles & Backtest results
  const [candles, setCandles] = useState([]);
  const [summary, setSummary] = useState(null);
  const [dailySummaries, setDailySummaries] = useState([]);
  const [aiModelMeta, setAiModelMeta] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  // Initialize and load bounds + health
  useEffect(() => {
    let isMounted = true;

    async function checkSystem() {
      try {
        const health = await fetchHealth();
        if (isMounted) {
          setApiOnline(health.status === 'online');
          if (health.database?.candleCount) {
            setDbCandleCount(health.database.candleCount);
          }
        }
      } catch (e) {
        if (isMounted) setApiOnline(false);
      }

      try {
        const bounds = await fetchDateBounds();
        if (isMounted) {
          setPresets(bounds.presets || []);
          setDateRangeBounds(bounds.dateRange);
        }
      } catch (e) {
        console.warn('Failed to load date presets:', e.message);
      }
    }

    checkSystem();

    // Auto-fetch the initial backtest range for instant visualization
    handleRunBacktest('2024-08-08', '2024-08-12');

    return () => {
      isMounted = false;
    };
  }, []);

  const handleRunBacktest = async (start = fromDate, end = toDate) => {
    if (!start || !end) return;
    setLoading(true);
    setError(null);

    try {
      const data = await fetchHistoricalCandles({
        fromDate: start,
        toDate: end,
        symbol: symbol,
      });

      if (data.success) {
        setCandles(data.candles || []);
        setSummary(data.summary || null);
        setDailySummaries(data.dailySummaries || []);
        setAiModelMeta(data.aiModelMeta || null);
        setApiOnline(true);
      } else {
        setError(data.error || 'Failed to fetch historical candles');
      }
    } catch (err) {
      console.error('[RunBacktest Error]', err);
      setError(err.message || 'Error connecting to strategyMonitorAPI on port 3002');
    } finally {
      setLoading(false);
    }
  };

  const handleSelectPreset = (preset) => {
    setFromDate(preset.from_date);
    setToDate(preset.to_date);
    handleRunBacktest(preset.from_date, preset.to_date);
  };

  const handleExportCsv = () => {
    if (!candles || candles.length === 0) return;

    const headers = ['Timestamp', 'Open', 'High', 'Low', 'Close', 'Volume', 'AI_Signal', 'Move_Score', 'Call_Score'];
    const rows = candles.map((c) => [
      c.timestamp,
      c.open,
      c.high,
      c.low,
      c.close,
      c.volume,
      c.ai_signal,
      c.move_score ?? '',
      c.call_score ?? '',
    ]);

    const csvContent =
      'data:text/csv;charset=utf-8,' +
      [headers.join(','), ...rows.map((e) => e.join(','))].join('\n');

    const encodedUri = encodeURI(csvContent);
    const link = document.createElement('a');
    link.setAttribute('href', encodedUri);
    link.setAttribute('download', `nifty_backtest_${fromDate}_to_${toDate}.csv`);
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
  };

  return (
    <div className="min-h-screen bg-[#080C14] text-slate-100 flex flex-col selection:bg-emerald-500/20">
      
      {/* Top Header with ONLINE vs OFFLINE Mode Segmented Switcher */}
      <Header
        mode={mode}
        setMode={setMode}
        apiOnline={apiOnline}
        dbCandleCount={dbCandleCount}
      />

      {/* Main Container */}
      <main className="flex-1 max-w-7xl w-full mx-auto px-4 lg:px-8 py-6">
        
        {/* Error Alert */}
        {error && (
          <div className="mb-6 p-4 rounded-xl bg-rose-950/40 border border-rose-500/40 text-rose-300 text-sm flex items-start gap-3 backdrop-blur-md">
            <AlertCircle className="w-5 h-5 text-rose-400 shrink-0 mt-0.5" />
            <div>
              <span className="font-bold">Execution Notice: </span>
              {error}
              <div className="text-xs text-rose-300/80 mt-1">
                Verify that strategyMonitorAPI is active on <code className="bg-rose-950 px-1 py-0.5 rounded">http://localhost:3002</code> and TimescaleDB is running on port 5432.
              </div>
            </div>
          </div>
        )}

        {/* ONLINE MODE: Show placeholder standby screen */}
        {mode === 'ONLINE' ? (
          <OnlineView onSwitchToOffline={() => setMode('OFFLINE')} />
        ) : (
          /* OFFLINE MODE: Control Panel & Results */
          <div>
            {/* Control Panel: Start Date, End Date, Submit / Run Backtest button */}
            <OfflineControlPanel
              fromDate={fromDate}
              setFromDate={setFromDate}
              toDate={toDate}
              setToDate={setToDate}
              symbol={symbol}
              setSymbol={setSymbol}
              onSubmit={() => handleRunBacktest(fromDate, toDate)}
              loading={loading}
              presets={presets}
              onSelectPreset={handleSelectPreset}
              dateRangeBounds={dateRangeBounds}
            />

            {/* Results Area */}
            {candles.length > 0 ? (
              <div>
                {/* KPI Metric Cards */}
                <MetricsCards summary={summary} candles={candles} />

                {/* View Mode Toggle: [ Table View ] / [ Chart View ] */}
                <ViewToggle
                  activeView={activeView}
                  setActiveView={setActiveView}
                  onExportCsv={handleExportCsv}
                  candleCount={candles.length}
                />

                {/* Render Selected View with Error Boundaries */}
                {activeView === 'CHART' && (
                  <ErrorBoundary title="Price Action Chart Error" onReset={() => setActiveView('TABLE')}>
                    <ChartView candles={candles} />
                  </ErrorBoundary>
                )}

                {activeView === 'TABLE' && (
                  <ErrorBoundary title="Historical Data Table Error">
                    <TableView candles={candles} dailySummaries={dailySummaries} aiModelMeta={aiModelMeta} />
                  </ErrorBoundary>
                )}

                {activeView === 'SPLIT' && (
                  <div className="grid grid-cols-1 xl:grid-cols-12 gap-6">
                    <div className="xl:col-span-7">
                      <ErrorBoundary title="Price Action Chart Error">
                        <ChartView candles={candles} />
                      </ErrorBoundary>
                    </div>
                    <div className="xl:col-span-5">
                      <ErrorBoundary title="Historical Data Table Error">
                        <TableView candles={candles} dailySummaries={dailySummaries} aiModelMeta={aiModelMeta} />
                      </ErrorBoundary>
                    </div>
                  </div>
                )}
              </div>
            ) : !loading ? (
              <div className="text-center py-16 px-4 rounded-2xl border border-dashed border-slate-800 bg-slate-900/30">
                <div className="w-12 h-12 mx-auto mb-3 rounded-full bg-slate-800 flex items-center justify-center text-slate-400">
                  <RefreshCw className="w-6 h-6" />
                </div>
                <h3 className="text-base font-bold text-white mb-1">No Candle Data Loaded</h3>
                <p className="text-xs text-slate-400 max-w-sm mx-auto mb-4">
                  Select a start and end date above or click a testing preset, then press "Submit / Run Backtest".
                </p>
              </div>
            ) : null}

          </div>
        )}

      </main>

      {/* Footer */}
      <footer className="border-t border-slate-900 py-4 px-4 text-center text-xs text-slate-400">
        <div className="max-w-7xl mx-auto flex flex-col sm:flex-row items-center justify-between gap-2">
          <div>
            QuantAI NIFTY Trading Engine &copy; 2026. Strictly confidential quantitative research.
          </div>
          <div className="font-mono text-[11px] text-slate-400">
            Frontend Port: <span className="text-emerald-400">3003</span> &bull; Bridge API Port: <span className="text-emerald-400">3002</span>
          </div>
        </div>
      </footer>

    </div>
  );
}
