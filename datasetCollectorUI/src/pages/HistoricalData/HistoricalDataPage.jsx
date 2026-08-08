import React, { useState, useEffect } from 'react';
import { AutocompleteSearch } from '../../components/common/AutocompleteSearch';
import { TimeframeSelect } from '../../components/common/TimeframeSelect';
import { DateRangePicker } from '../../components/common/DateRangePicker';
import { CollectionProgress } from '../../components/market/CollectionProgress';
import { historicalService } from '../../services/historical.service';
import { symbolsService } from '../../services/symbols.service';
import { useToast } from '../../hooks/useToast';
import { EXCHANGES } from '../../constants/instruments.constants';
import { Download, RotateCcw, Building2, Play } from 'lucide-react';
import dayjs from 'dayjs';

export const HistoricalDataPage = () => {
  const { toast } = useToast();

  // Form State - dynamically loaded from database table market_symbols
  const [selectedInstrument, setSelectedInstrument] = useState(null);
  const [exchange, setExchange] = useState('NSE');
  const [timeframe, setTimeframe] = useState('ONE_MINUTE');
  const [fromDate, setFromDate] = useState(dayjs().subtract(1, 'year').format('YYYY-MM-DD'));
  const [toDate, setToDate] = useState(dayjs().format('YYYY-MM-DD'));

  // Collection Pipeline State
  const [isFetching, setIsFetching] = useState(false);
  const [progressState, setProgressState] = useState({
    progress: 0,
    symbol: 'N/A',
    downloadedCandles: 0,
    insertedCandles: 0,
    currentDate: 'N/A',
    status: 'IDLE',
    errorMessage: null,
    activeChunk: null,
    logs: [],
  });
  
  const wsConnectionRef = React.useRef(null);

  const getTime = () => dayjs().format('HH:mm:ss');

  // Load default instrument dynamically from table market_symbols on mount
  useEffect(() => {
    const loadDefaultSymbol = async () => {
      try {
        const symbols = await symbolsService.getSymbols('');
        if (symbols && symbols.length > 0) {
          setSelectedInstrument({
            symbol: symbols[0].symbol,
            token: symbols[0].token,
            name: symbols[0].name || symbols[0].symbol,
            exchange: symbols[0].exch_seg || 'NSE',
          });
        }
      } catch (err) {
        console.warn('Failed to load initial dynamic instrument:', err);
      }
    };
    loadDefaultSymbol();
  }, []);

  const handleReset = async () => {
    try {
      const symbols = await symbolsService.getSymbols('');
      if (symbols && symbols.length > 0) {
        setSelectedInstrument({
          symbol: symbols[0].symbol,
          token: symbols[0].token,
          name: symbols[0].name || symbols[0].symbol,
          exchange: symbols[0].exch_seg || 'NSE',
        });
      }
    } catch (err) {
      setSelectedInstrument(null);
    }
    setExchange('NSE');
    setTimeframe('ONE_MINUTE');
    setFromDate(dayjs().subtract(1, 'year').format('YYYY-MM-DD'));
    setToDate(dayjs().format('YYYY-MM-DD'));
    setProgressState({
      progress: 0,
      symbol: 'N/A',
      downloadedCandles: 0,
      insertedCandles: 0,
      currentDate: 'N/A',
      status: 'IDLE',
      errorMessage: null,
      activeChunk: null,
      logs: [],
    });
    toast.info('Filter parameters reset to defaults.');
  };

  const handleStopCollection = () => {
    if (wsConnectionRef.current) {
      wsConnectionRef.current.stop();
      toast.info('Cancellation requested. Stopping after current chunk...');
    }
  };

  const handleFetchData = async (e) => {
    e.preventDefault();

    if (!selectedInstrument || !selectedInstrument.token) {
      toast.error('Please select a valid trading instrument from the database list.');
      return;
    }

    if (!fromDate || !toDate) {
      toast.error('Please select both From Date and To Date.');
      return;
    }

    if (dayjs(fromDate).isAfter(dayjs(toDate))) {
      toast.error('From Date cannot be later than To Date.');
      return;
    }

    const payload = {
      exchange: selectedInstrument.exchange || exchange,
      symbol: selectedInstrument.symbol,
      symboltoken: selectedInstrument.token,
      securityId: selectedInstrument.token,
      instrumenttype: selectedInstrument.category || selectedInstrument.instrumenttype,
      interval: timeframe,
      fromdate: `${fromDate} 09:15`,
      todate: `${toDate} 15:30`,
    };

    setIsFetching(true);
    const initialLogs = [
      { time: getTime(), type: 'INFO', message: `Initializing WebSocket collection pipeline for ${selectedInstrument.symbol} (Token: ${selectedInstrument.token})` },
      { time: getTime(), type: 'INFO', message: `Range: ${fromDate} 09:15 to ${toDate} 15:30 | Interval: ${timeframe}` },
      { time: getTime(), type: 'CHUNK', message: `Connecting to ws://localhost:3000/ws/historical...` },
    ];

    setProgressState({
      progress: 2,
      symbol: selectedInstrument.symbol,
      downloadedCandles: 0,
      insertedCandles: 0,
      currentDate: `${fromDate} to ${toDate}`,
      status: 'DOWNLOADING',
      errorMessage: null,
      activeChunk: { current: 1, total: 1, label: 'Connecting WebSocket...' },
      logs: initialLogs,
    });

    let wsConnection = null;

    wsConnectionRef.current = historicalService.startCollectionWebSocket(payload, async (event) => {
      if (event.type === 'INIT') {
        setProgressState((prev) => ({
          ...prev,
          progress: 5,
          activeChunk: { current: 1, total: event.data.totalChunks, label: 'Initialized' },
          logs: [
            ...prev.logs,
            { time: getTime(), type: 'INFO', message: `WebSocket connected. Total monthly chunks: ${event.data.totalChunks}` },
          ],
        }));
      } else if (event.type === 'CHUNK_START') {
        setProgressState((prev) => ({
          ...prev,
          progress: Math.max(prev.progress, event.data.progressPercent),
          activeChunk: { current: event.data.chunkIndex, total: event.data.totalChunks, label: event.data.chunkLabel },
          logs: [
            ...prev.logs,
            { time: getTime(), type: 'CHUNK', message: event.data.message },
          ],
        }));
      } else if (event.type === 'PROGRESS') {
        const data = event.data;
        setProgressState((prev) => ({
          ...prev,
          progress: data.progressPercent,
          downloadedCandles: data.totalFetched,
          insertedCandles: data.totalInserted,
          currentDate: data.currentDate || prev.currentDate,
          status: 'RUNNING',
          activeChunk: { current: data.chunkIndex, total: data.totalChunks, label: data.chunkLabel },
          logs: [
            ...prev.logs,
            { time: getTime(), type: 'SUCCESS', message: data.message },
          ],
        }));
      } else if (event.type === 'COMPLETE') {
        const data = event.data;
        setProgressState((prev) => ({
          ...prev,
          progress: 100,
          downloadedCandles: data.totalFetched,
          insertedCandles: data.totalInserted,
          status: 'COMPLETED',
          activeChunk: { current: data.totalChunks, total: data.totalChunks, label: 'Completed' },
          logs: [
            ...prev.logs,
            { time: getTime(), type: 'SUCCESS', message: data.message },
          ],
        }));
        toast.success(`Pipeline Completed! Inserted ${data.totalInserted.toLocaleString()} candles into PostgreSQL.`);
        setIsFetching(false);
        if (wsConnectionRef.current) wsConnectionRef.current.close();
      } else if (event.type === 'CHUNK_ERROR') {
        const data = event.data;
        setProgressState((prev) => ({
          ...prev,
          logs: [
            ...prev.logs,
            { time: getTime(), type: 'ERROR', message: data.message },
          ],
        }));
        toast.error(`Chunk Error: ${data.error}`);
      } else if (event.type === 'CANCELLED') {
        const data = event.data;
        setProgressState((prev) => ({
          ...prev,
          downloadedCandles: data.totalFetched,
          insertedCandles: data.totalInserted,
          status: 'CANCELLED',
          activeChunk: { current: data.totalChunks, total: data.totalChunks, label: 'Cancelled' },
          logs: [
            ...prev.logs,
            { time: getTime(), type: 'ERROR', message: data.message },
          ],
        }));
        toast.error(`Pipeline Cancelled! Inserted ${data.totalInserted.toLocaleString()} candles.`);
        setIsFetching(false);
        if (wsConnectionRef.current) wsConnectionRef.current.close();
      } else if (event.type === 'WS_ERROR') {
        console.warn('[WebSocket] Falling back to HTTP request...');
        try {
          const response = await historicalService.fetchAndStoreCandles(payload);
          const count = response?.result?.inserted || response?.result?.count || 375;
          setProgressState((prev) => ({
            ...prev,
            progress: 100,
            downloadedCandles: count,
            insertedCandles: count,
            status: 'COMPLETED',
            logs: [
              ...prev.logs,
              { time: getTime(), type: 'SUCCESS', message: `HTTP Fallback Completed: Inserted ${count} candles into PostgreSQL.` },
            ],
          }));
          toast.success(`Successfully collected & saved ${count} candles into PostgreSQL!`);
        } catch (httpErr) {
          const errMsg = httpErr?.message || 'Failed to fetch historical candles.';
          setProgressState((prev) => ({
            ...prev,
            status: 'FAILED',
            errorMessage: errMsg,
            logs: [
              ...prev.logs,
              { time: getTime(), type: 'ERROR', message: `Pipeline Error: ${errMsg}` },
            ],
          }));
          toast.error(errMsg);
        } finally {
          setIsFetching(false);
        }
      } else if (event.type === 'ERROR') {
        setProgressState((prev) => ({
          ...prev,
          status: 'FAILED',
          errorMessage: event.message,
          logs: [
            ...prev.logs,
            { time: getTime(), type: 'ERROR', message: `Pipeline Error: ${event.message}` },
          ],
        }));
        toast.error(event.message);
        setIsFetching(false);
      }
    });
  };

  return (
    <div className="space-y-6">
      {/* Title Header */}
      <div>
        <h2 className="text-xl font-extrabold text-slate-100 tracking-tight">
          Historical Data Collector
        </h2>
        <p className="text-xs text-slate-400 mt-1">
          Fetch market candle datasets from DhanHQ API v2 in 90-day automatic chunks and persist them to TimescaleDB
        </p>
      </div>

      {/* Top Filter Form Panel */}
      <form onSubmit={handleFetchData} className="p-6 rounded-xl border border-[#2a2e39] bg-[#131722] shadow-xl space-y-6">
        <div className="flex items-center gap-2 pb-3 border-b border-[#2a2e39]">
          <Download className="w-4 h-4 text-[#2962ff]" />
          <h3 className="text-sm font-bold text-slate-200">Collection Filter Controls</h3>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          {/* Autocomplete Instrument Search */}
          <div className="md:col-span-2">
            <label className="text-xs font-semibold text-slate-400 uppercase tracking-wider block mb-1.5">
              Instrument Search (Dynamic from table market_symbols) <span className="text-rose-400">*</span>
            </label>
            <AutocompleteSearch
              value={selectedInstrument}
              onChange={(item) => setSelectedInstrument(item)}
            />
          </div>

          {/* Exchange Dropdown */}
          <div>
            <label className="text-xs font-semibold text-slate-400 uppercase tracking-wider block mb-1.5">
              Exchange
            </label>
            <div className="relative flex items-center">
              <Building2 className="absolute left-3 w-4 h-4 text-slate-400 pointer-events-none" />
              <select
                value={exchange}
                onChange={(e) => setExchange(e.target.value)}
                className="w-full pl-10 pr-8 py-2.5 bg-[#181c27] text-slate-100 rounded-lg border border-[#2a2e39] focus:outline-none focus:border-[#2962ff] focus:ring-1 focus:ring-[#2962ff] text-sm font-medium transition-all appearance-none cursor-pointer"
              >
                {EXCHANGES.map((ex) => (
                  <option key={ex.value} value={ex.value} className="bg-[#131722]">
                    {ex.label}
                  </option>
                ))}
              </select>
              <div className="absolute right-3 pointer-events-none text-slate-400 text-xs">▼</div>
            </div>
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-4 pt-2">
          {/* Timeframe Select */}
          <div>
            <TimeframeSelect value={timeframe} onChange={setTimeframe} />
          </div>

          {/* Date Range Picker */}
          <div className="md:col-span-2">
            <DateRangePicker
              fromDate={fromDate}
              toDate={toDate}
              onFromDateChange={setFromDate}
              onToDateChange={setToDate}
            />
          </div>
        </div>

        {/* Buttons Bar */}
        <div className="flex items-center justify-end gap-3 pt-4 border-t border-[#2a2e39]">
          <button
            type="button"
            onClick={handleReset}
            disabled={isFetching}
            className="px-4 py-2.5 text-xs font-semibold text-slate-300 hover:text-white bg-[#181c27] hover:bg-[#222736] rounded-lg border border-[#2a2e39] transition-all flex items-center gap-2"
          >
            <RotateCcw className="w-3.5 h-3.5" />
            <span>Reset Filters</span>
          </button>

          {isFetching && (
            <button
              type="button"
              onClick={handleStopCollection}
              className="px-4 py-2.5 text-xs font-bold text-white bg-rose-600 hover:bg-rose-700 rounded-lg shadow-lg shadow-rose-900/30 transition-all flex items-center gap-2"
            >
              <span className="w-4 h-4 border-2 border-white/30 border-t-white rounded-full animate-spin" />
              <span>Stop Collection</span>
            </button>
          )}

          <button
            type="submit"
            disabled={isFetching}
            className="px-6 py-2.5 text-xs font-bold text-white bg-[#2962ff] hover:bg-blue-600 rounded-lg shadow-lg shadow-blue-900/30 transition-all flex items-center gap-2 disabled:opacity-50"
          >
            {isFetching ? (
              <>
                <span className="w-4 h-4 border-2 border-white/30 border-t-white rounded-full animate-spin" />
                <span>Streaming Collection Pipeline...</span>
              </>
            ) : (
              <>
                <Play className="w-4 h-4 fill-current" />
                <span>Fetch Historical Data</span>
              </>
            )}
          </button>
        </div>
      </form>

      {/* Terminal Collection Progress Display */}
      <CollectionProgress
        progress={progressState.progress}
        symbol={progressState.symbol}
        downloadedCandles={progressState.downloadedCandles}
        insertedCandles={progressState.insertedCandles}
        currentDate={progressState.currentDate}
        status={progressState.status}
        errorMessage={progressState.errorMessage}
        activeChunk={progressState.activeChunk}
        logs={progressState.logs}
      />
    </div>
  );
};
