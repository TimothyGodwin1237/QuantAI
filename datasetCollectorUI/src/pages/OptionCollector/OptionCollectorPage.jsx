import React, { useState, useEffect, useRef } from 'react';
import { optionHistoricalService } from '../../services/optionHistorical.service';
import { useToast } from '../../hooks/useToast';
import {
  Layers,
  Play,
  RotateCcw,
  Calendar,
  Clock,
  TrendingUp,
  Database,
  CheckCircle2,
  AlertCircle,
  BarChart3,
  FileSpreadsheet,
  Activity,
  Terminal
} from 'lucide-react';
import dayjs from 'dayjs';

const GUARANTEED_MAJOR_INDICES = [
  { token: '13', symbol: 'NIFTY', name: 'Nifty 50 Index', exch_seg: 'IDX_I', instrumenttype: 'INDEX', lotsize: '1' },
  { token: '25', symbol: 'BANKNIFTY', name: 'Nifty Bank Index', exch_seg: 'IDX_I', instrumenttype: 'INDEX', lotsize: '1' },
  { token: '27', symbol: 'FINNIFTY', name: 'Nifty Financial Services', exch_seg: 'IDX_I', instrumenttype: 'INDEX', lotsize: '1' },
  { token: '28', symbol: 'MIDCPNIFTY', name: 'Nifty Midcap Select', exch_seg: 'IDX_I', instrumenttype: 'INDEX', lotsize: '1' },
  { token: '51', symbol: 'SENSEX', name: 'S&P BSE SENSEX', exch_seg: 'IDX_I', instrumenttype: 'INDEX', lotsize: '1' },
  { token: '52', symbol: 'BANKEX', name: 'S&P BSE BANKEX', exch_seg: 'IDX_I', instrumenttype: 'INDEX', lotsize: '1' }
];

const EXPIRY_OPTIONS = [
  { label: 'Weekly Near', expiryFlag: 'WEEK', expiryCode: 1 },
  { label: 'Weekly Next', expiryFlag: 'WEEK', expiryCode: 2 }
];

export const OptionCollectorPage = () => {
  const { toast } = useToast();

  const [selectedSymbolToken, setSelectedSymbolToken] = useState('13');
  const [selectedExpiryIndex, setSelectedExpiryIndex] = useState(0);
  const [fromDate, setFromDate] = useState(dayjs().subtract(30, 'days').format('YYYY-MM-DD'));
  const [toDate, setToDate] = useState(dayjs().format('YYYY-MM-DD'));
  const [strikeRange, setStrikeRange] = useState(5);

  const [isFetching, setIsFetching] = useState(false);
  const [progressState, setProgressState] = useState({
    progress: 0,
    symbol: 'N/A',
    currentChunk: 0,
    totalChunks: 0,
    currentStep: 0,
    totalSteps: 0,
    activeOptionType: 'N/A',
    rowsReceived: 0,
    rowsInserted: 0,
    totalApiCalls: 0,
    estRemainingSec: 0,
    status: 'IDLE', // IDLE, DOWNLOADING, COMPLETED, FAILED
    errorMessage: null,
    logs: [],
  });

  const [summaryState, setSummaryState] = useState(null);
  const logTerminalRef = useRef(null);
  const wsConnectionRef = useRef(null);

  const getTime = () => dayjs().format('HH:mm:ss');

  // Auto scroll console terminal
  useEffect(() => {
    if (logTerminalRef.current) {
      logTerminalRef.current.scrollTop = logTerminalRef.current.scrollHeight;
    }
  }, [progressState.logs]);

  // Dynamic Document Title based on status and visibility
  useEffect(() => {
    const updateTitle = () => {
      const isCollecting = isFetching && progressState.status === 'DOWNLOADING';
      const isHidden = document.hidden;
      
      let newTitle = 'QuantAI Data Collector';
      
      if (isHidden) {
        if (isCollecting) {
          newTitle = `[RUNNING BACKGROUND] ⏳ ${progressState.progress}%`;
        } else {
          newTitle = '⚠️ QuantAI - Idle (Come Back!)';
        }
      } else {
        if (isCollecting) {
          newTitle = `🟢 Collecting... [${progressState.progress}%]`;
        } else if (progressState.status === 'COMPLETED') {
          newTitle = `✅ Completed - QuantAI`;
        } else if (progressState.status === 'FAILED') {
          newTitle = `❌ Failed - QuantAI`;
        }
      }
      
      document.title = newTitle;
    };

    updateTitle(); // Update immediately on state change
    
    document.addEventListener('visibilitychange', updateTitle);
    
    return () => {
      document.removeEventListener('visibilitychange', updateTitle);
    };
  }, [isFetching, progressState.progress, progressState.status]);

  const selectedIndexObj = GUARANTEED_MAJOR_INDICES.find(i => i.token === selectedSymbolToken) || GUARANTEED_MAJOR_INDICES[0];
  const selectedExpiryObj = EXPIRY_OPTIONS[selectedExpiryIndex] || EXPIRY_OPTIONS[0];

  const handleReset = () => {
    setSelectedSymbolToken('13');
    setSelectedExpiryIndex(0);
    setFromDate(dayjs().subtract(30, 'days').format('YYYY-MM-DD'));
    setToDate(dayjs().format('YYYY-MM-DD'));
    setStrikeRange(5);
    setProgressState({
      progress: 0,
      symbol: 'N/A',
      currentChunk: 0,
      totalChunks: 0,
      currentStep: 0,
      totalSteps: 0,
      activeOptionType: 'N/A',
      activeStrike: 'N/A',
      chunkDateRange: 'N/A',
      rowsReceived: 0,
      rowsInserted: 0,
      totalApiCalls: 0,
      estRemainingSec: 0,
      status: 'IDLE',
      errorMessage: null,
      logs: [],
    });
    setSummaryState(null);
    toast.info('Option collection filters reset to defaults.');
  };

  const handleStopCollection = () => {
    if (wsConnectionRef.current) {
      wsConnectionRef.current.stop();
      toast.info('Cancellation requested. Stopping after current chunk...');
    }
  };

  const handleFetchData = (e) => {
    e.preventDefault();

    if (!fromDate || !toDate) {
      toast.error('Please select both From Date and To Date.');
      return;
    }

    if (dayjs(fromDate).isAfter(dayjs(toDate))) {
      toast.error('From Date cannot be later than To Date.');
      return;
    }

    const payload = {
      symbol: selectedIndexObj.symbol,
      securityId: selectedIndexObj.token,
      expiryFlag: selectedExpiryObj.expiryFlag,
      expiryCode: selectedExpiryObj.expiryCode,
      fromdate: `${fromDate} 09:15`,
      todate: `${toDate} 15:30`,
      strikeRange,
    };

    setIsFetching(true);
    setSummaryState(null);

    const initialLogs = [
      { time: getTime(), type: 'INFO', message: `Initializing Option Candle Collector for ${selectedIndexObj.symbol} (${selectedExpiryObj.label})` },
      { time: getTime(), type: 'INFO', message: `Date Range: ${fromDate} to ${toDate} | Target DB: raw_option_candles` },
      { time: getTime(), type: 'CHUNK', message: `Connecting to WebSocket ws://localhost:3000/ws/historical...` },
    ];

    setProgressState({
      progress: 2,
      symbol: selectedIndexObj.symbol,
      currentChunk: 1,
      totalChunks: 1,
      currentStep: 0,
      totalSteps: 2,
      activeOptionType: 'INITIALIZING',
      activeStrike: 'INITIALIZING',
      chunkDateRange: 'INITIALIZING',
      rowsReceived: 0,
      rowsInserted: 0,
      totalApiCalls: 0,
      estRemainingSec: 0,
      status: 'DOWNLOADING',
      errorMessage: null,
      logs: initialLogs,
    });

    wsConnectionRef.current = optionHistoricalService.startOptionCollectionWebSocket(payload, async (event) => {
      if (event.type === 'INIT') {
        setProgressState((prev) => ({
          ...prev,
          progress: 5,
          totalChunks: event.data.totalChunks,
          totalSteps: event.data.totalSteps,
          logs: [
            ...prev.logs,
            { time: getTime(), type: 'INFO', message: `WebSocket Connected! Total 30-day chunks: ${event.data.totalChunks} (Total Steps: ${event.data.totalSteps})` },
          ],
        }));
      } else if (event.type === 'CHUNK_START') {
        const data = event.data;
        setProgressState((prev) => ({
          ...prev,
          progress: Math.max(prev.progress, data.progressPercent),
          currentChunk: data.chunkIndex,
          totalChunks: data.totalChunks,
          currentStep: data.currentStep,
          totalSteps: data.totalSteps,
          activeOptionType: data.optionType,
          activeStrike: data.strike || 'N/A',
          chunkDateRange: data.fromdate && data.todate ? `${data.fromdate} to ${data.todate}` : 'N/A',
          logs: [
            ...prev.logs,
            { time: getTime(), type: 'CHUNK', message: data.message },
          ],
        }));
      } else if (event.type === 'PROGRESS') {
        const data = event.data;
        setProgressState((prev) => ({
          ...prev,
          progress: data.progressPercent,
          currentChunk: data.chunkIndex,
          totalChunks: data.totalChunks,
          currentStep: data.currentStep,
          totalSteps: data.totalSteps,
          activeOptionType: data.optionType,
          activeStrike: data.strike || prev.activeStrike,
          rowsReceived: data.totalFetched,
          rowsInserted: data.totalInserted,
          totalApiCalls: data.totalApiCalls,
          estRemainingSec: data.estRemainingSec || 0,
          status: 'DOWNLOADING',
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
          rowsReceived: data.totalFetched,
          rowsInserted: data.totalInserted,
          totalApiCalls: data.totalApiCalls,
          status: 'COMPLETED',
          logs: [
            ...prev.logs,
            { time: getTime(), type: 'SUCCESS', message: data.message },
          ],
        }));

        const totalSec = data.totalTimeSec || 0;
        const timeFormatted = totalSec > 60 ? `${Math.floor(totalSec / 60)}m ${Math.floor(totalSec % 60)}s` : `${totalSec}s`;

        setSummaryState({
          selectedIndex: selectedIndexObj.name,
          selectedExpiry: selectedExpiryObj.label,
          fromDate,
          toDate,
          numberOfDays: dayjs(toDate).diff(dayjs(fromDate), 'day') + 1,
          totalChunks: data.totalChunks,
          totalApiCalls: data.totalApiCalls,
          totalRowsReceived: data.totalFetched,
          totalRowsInserted: data.totalInserted,
          totalTimeTaken: timeFormatted,
        });

        toast.success(`Option Pipeline Complete! Inserted ${data.totalInserted.toLocaleString()} rows into PostgreSQL.`);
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
          rowsReceived: data.totalFetched,
          rowsInserted: data.totalInserted,
          totalApiCalls: data.totalApiCalls,
          status: 'CANCELLED',
          logs: [
            ...prev.logs,
            { time: getTime(), type: 'ERROR', message: data.message },
          ],
        }));

        const totalSec = data.totalTimeSec || 0;
        const timeFormatted = totalSec > 60 ? `${Math.floor(totalSec / 60)}m ${Math.floor(totalSec % 60)}s` : `${totalSec}s`;

        setSummaryState({
          selectedIndex: selectedIndexObj.name,
          selectedExpiry: selectedExpiryObj.label,
          fromDate,
          toDate,
          numberOfDays: dayjs(toDate).diff(dayjs(fromDate), 'day') + 1,
          totalChunks: data.totalChunks,
          totalApiCalls: data.totalApiCalls,
          totalRowsReceived: data.totalFetched,
          totalRowsInserted: data.totalInserted,
          totalTimeTaken: timeFormatted,
        });

        toast.error(`Option Pipeline Cancelled. Inserted ${data.totalInserted.toLocaleString()} rows.`);
        setIsFetching(false);
        if (wsConnectionRef.current) wsConnectionRef.current.close();
      } else if (event.type === 'WS_ERROR') {
        console.warn('[WebSocket] Option Collector falling back to HTTP...');
        try {
          const response = await optionHistoricalService.fetchAndStoreOptionCandles(payload);
          const resData = response?.result || {};
          const inserted = resData.totalInserted || 0;
          const fetched = resData.totalFetched || 0;

          setProgressState((prev) => ({
            ...prev,
            progress: 100,
            rowsReceived: fetched,
            rowsInserted: inserted,
            totalApiCalls: resData.totalApiCalls || 2,
            status: 'COMPLETED',
            logs: [
              ...prev.logs,
              { time: getTime(), type: 'SUCCESS', message: `HTTP Fallback Completed: Saved ${inserted} rows in DB.` },
            ],
          }));

          setSummaryState({
            selectedIndex: selectedIndexObj.name,
            selectedExpiry: selectedExpiryObj.label,
            fromDate,
            toDate,
            totalChunks: resData.totalChunks || 1,
            totalApiCalls: resData.totalApiCalls || 2,
            totalRowsReceived: fetched,
            totalRowsInserted: inserted,
            totalTimeTaken: 'N/A (HTTP)',
          });

          toast.success(`Successfully collected & saved ${inserted} option candles!`);
        } catch (httpErr) {
          const errMsg = httpErr?.message || 'Failed to fetch option candles.';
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
        <h2 className="text-xl font-extrabold text-slate-100 tracking-tight flex items-center gap-2.5">
          <Layers className="w-6 h-6 text-[#2962ff]" />
          <span>Option Candle Collector</span>
        </h2>
        <p className="text-xs text-slate-400 mt-1">
          Fetch 1-minute rolling option candles (CALL & PUT) from DhanHQ API v2 in automatic 30-day chunks and store them in database table <code className="text-blue-400 font-mono">raw_option_candles</code>
        </p>
      </div>

      {/* Filter Form Controls Card */}
      <form onSubmit={handleFetchData} className="p-6 rounded-xl border border-[#2a2e39] bg-[#131722] shadow-xl space-y-6">
        <div className="flex items-center gap-2 pb-3 border-b border-[#2a2e39]">
          <Activity className="w-4 h-4 text-[#2962ff]" />
          <h3 className="text-sm font-bold text-slate-200">Option Collection Controls</h3>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-5 gap-4">
          {/* Index Dropdown */}
          <div>
            <label className="text-xs font-semibold text-slate-400 uppercase tracking-wider block mb-1.5">
              Index <span className="text-rose-400">*</span>
            </label>
            <div className="relative flex items-center">
              <TrendingUp className="absolute left-3 w-4 h-4 text-amber-400 pointer-events-none" />
              <select
                value={selectedSymbolToken}
                onChange={(e) => setSelectedSymbolToken(e.target.value)}
                className="w-full pl-10 pr-8 py-2.5 bg-[#181c27] text-slate-100 rounded-lg border border-[#2a2e39] focus:outline-none focus:border-[#2962ff] focus:ring-1 focus:ring-[#2962ff] text-sm font-semibold transition-all appearance-none cursor-pointer"
              >
                {GUARANTEED_MAJOR_INDICES.map((idx) => (
                  <option key={idx.token} value={idx.token} className="bg-[#131722]">
                    {idx.symbol} ({idx.name})
                  </option>
                ))}
              </select>
              <div className="absolute right-3 pointer-events-none text-slate-400 text-xs">▼</div>
            </div>
          </div>

          {/* Expiry Dropdown */}
          <div>
            <label className="text-xs font-semibold text-slate-400 uppercase tracking-wider block mb-1.5">
              Expiry Type <span className="text-rose-400">*</span>
            </label>
            <div className="relative flex items-center">
              <Clock className="absolute left-3 w-4 h-4 text-blue-400 pointer-events-none" />
              <select
                value={selectedExpiryIndex}
                onChange={(e) => setSelectedExpiryIndex(parseInt(e.target.value, 10))}
                className="w-full pl-10 pr-8 py-2.5 bg-[#181c27] text-slate-100 rounded-lg border border-[#2a2e39] focus:outline-none focus:border-[#2962ff] focus:ring-1 focus:ring-[#2962ff] text-sm font-semibold transition-all appearance-none cursor-pointer"
              >
                {EXPIRY_OPTIONS.map((exp, idx) => (
                  <option key={exp.label} value={idx} className="bg-[#131722]">
                    {exp.label} ({exp.expiryFlag} #{exp.expiryCode})
                  </option>
                ))}
              </select>
              <div className="absolute right-3 pointer-events-none text-slate-400 text-xs">▼</div>
            </div>
          </div>

          {/* From Date */}
          <div>
            <label className="text-xs font-semibold text-slate-400 uppercase tracking-wider block mb-1.5 flex justify-between">
              <span>From Date</span>
              <span className="text-blue-400 font-bold bg-blue-500/10 px-2 py-0.5 rounded">
                {dayjs(toDate).isValid() && dayjs(fromDate).isValid() ? `${dayjs(toDate).diff(dayjs(fromDate), 'day') + 1} Days` : ''}
              </span>
            </label>
            <div className="relative flex items-center">
              <Calendar className="absolute left-3 w-4 h-4 text-slate-400 pointer-events-none" />
              <input
                type="date"
                value={fromDate}
                onChange={(e) => setFromDate(e.target.value)}
                className="w-full pl-10 pr-3 py-2 bg-[#181c27] text-slate-100 rounded-lg border border-[#2a2e39] focus:outline-none focus:border-[#2962ff] focus:ring-1 focus:ring-[#2962ff] text-sm font-medium transition-all"
              />
            </div>
          </div>

          {/* To Date */}
          <div>
            <label className="text-xs font-semibold text-slate-400 uppercase tracking-wider block mb-1.5">
              To Date
            </label>
            <div className="relative flex items-center">
              <Calendar className="absolute left-3 w-4 h-4 text-slate-400 pointer-events-none" />
              <input
                type="date"
                value={toDate}
                onChange={(e) => setToDate(e.target.value)}
                className="w-full pl-10 pr-3 py-2 bg-[#181c27] text-slate-100 rounded-lg border border-[#2a2e39] focus:outline-none focus:border-[#2962ff] focus:ring-1 focus:ring-[#2962ff] text-sm font-medium transition-all"
              />
            </div>
          </div>

          {/* Strike Range Dropdown */}
          <div>
            <label className="text-xs font-semibold text-slate-400 uppercase tracking-wider block mb-1.5 flex justify-between">
              <span>Strike Range</span>
            </label>
            <div className="relative flex items-center">
              <Layers className="absolute left-3 w-4 h-4 text-emerald-400 pointer-events-none" />
              <select
                value={strikeRange}
                onChange={(e) => setStrikeRange(parseInt(e.target.value, 10))}
                className="w-full pl-10 pr-8 py-2 bg-[#181c27] text-slate-100 rounded-lg border border-[#2a2e39] focus:outline-none focus:border-[#2962ff] focus:ring-1 focus:ring-[#2962ff] text-sm font-medium transition-all appearance-none cursor-pointer"
              >
                {[...Array(11).keys()].map(num => (
                  <option key={num} value={num} className="bg-[#131722]">
                    {num} {num === 0 ? '(ATM only)' : `(±${num}, ${num * 2 + 1} strikes)`}
                  </option>
                ))}
              </select>
              <div className="absolute right-3 pointer-events-none text-slate-400 text-xs">▼</div>
            </div>
            <p className="text-[10px] text-slate-500 mt-1">Select ±N strikes around ATM</p>
          </div>
        </div>

        {/* Informational Note */}
        <div className="p-3.5 bg-[#0b0e14] rounded-lg border border-[#2a2e39] text-xs text-slate-400 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <span className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse" />
            <span>Automated Collection: Backend will fetch <strong>BOTH CALL and PUT</strong> options for every 30-day chunk automatically.</span>
          </div>
          <span className="text-[11px] font-mono text-slate-500">API: /charts/rollingoption</span>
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
                <span>Streaming Option Collection...</span>
              </>
            ) : (
              <>
                <Play className="w-4 h-4 fill-current" />
                <span>Fetch & Store Option Candles</span>
              </>
            )}
          </button>
        </div>
      </form>

      {/* Progress Card */}
      <div className="p-6 rounded-xl border border-[#2a2e39] bg-[#131722] shadow-xl space-y-6">
        <div className="flex items-center justify-between pb-3 border-b border-[#2a2e39]">
          <div className="flex items-center gap-2">
            <BarChart3 className="w-4 h-4 text-[#2962ff]" />
            <h3 className="text-sm font-bold text-slate-200">Collection Progress</h3>
          </div>
          <span className={`text-xs font-bold px-2.5 py-0.5 rounded-full uppercase tracking-wider ${
            progressState.status === 'COMPLETED'
              ? 'bg-emerald-500/10 text-emerald-400 border border-emerald-500/30'
              : progressState.status === 'DOWNLOADING'
              ? 'bg-blue-500/10 text-blue-400 border border-blue-500/30 animate-pulse'
              : progressState.status === 'FAILED'
              ? 'bg-rose-500/10 text-rose-400 border border-rose-500/30'
              : 'bg-slate-700/30 text-slate-400'
          }`}>
            {progressState.status}
          </span>
        </div>

        {/* Progress Metrics Grid */}
        <div className="grid grid-cols-2 md:grid-cols-4 lg:grid-cols-4 gap-3">
          <div className="p-3 bg-[#181c27] rounded-lg border border-[#2a2e39]">
            <span className="text-[10px] font-bold text-slate-400 uppercase tracking-wider block mb-1">Current Chunk</span>
            <span className="text-base font-extrabold text-slate-100 font-mono-num">
              {progressState.currentChunk} / {progressState.totalChunks || 1}
            </span>
          </div>

          <div className="p-3 bg-[#181c27] rounded-lg border border-[#2a2e39]">
            <span className="text-[10px] font-bold text-slate-400 uppercase tracking-wider block mb-1">Total API Calls</span>
            <span className="text-base font-extrabold text-blue-400 font-mono-num">
              {progressState.totalApiCalls}
            </span>
          </div>

          <div className="p-3 bg-[#181c27] rounded-lg border border-[#2a2e39]">
            <span className="text-[10px] font-bold text-slate-400 uppercase tracking-wider block mb-1">Current Expiry</span>
            <span className="text-sm font-bold text-amber-400 truncate block">
              {selectedExpiryObj.label}
            </span>
          </div>

          <div className="p-3 bg-[#181c27] rounded-lg border border-[#2a2e39]">
            <span className="text-[10px] font-bold text-slate-400 uppercase tracking-wider block mb-1">Active Strike</span>
            <span className="text-sm font-extrabold text-[#2962ff] truncate block">
              {progressState.activeStrike}
            </span>
          </div>

          <div className="p-3 bg-[#181c27] rounded-lg border border-[#2a2e39]">
            <span className="text-[10px] font-bold text-slate-400 uppercase tracking-wider block mb-1">Option Type</span>
            <span className={`inline-block px-2 py-0.5 text-xs font-bold rounded uppercase tracking-wider ${
              progressState.activeOptionType === 'CALL'
                ? 'bg-emerald-500/20 text-emerald-400 border border-emerald-500/30'
                : progressState.activeOptionType === 'PUT'
                ? 'bg-rose-500/20 text-rose-400 border border-rose-500/30'
                : 'bg-slate-700/40 text-slate-300'
            }`}>
              {progressState.activeOptionType}
            </span>
          </div>

          <div className="p-3 bg-[#181c27] rounded-lg border border-[#2a2e39]">
            <span className="text-[10px] font-bold text-slate-400 uppercase tracking-wider block mb-1">Rows Received</span>
            <span className="text-base font-extrabold text-slate-100 font-mono-num">
              {progressState.rowsReceived.toLocaleString()}
            </span>
          </div>

          <div className="p-3 bg-[#181c27] rounded-lg border border-[#2a2e39]">
            <span className="text-[10px] font-bold text-slate-400 uppercase tracking-wider block mb-1">Rows Inserted</span>
            <span className="text-base font-extrabold text-emerald-400 font-mono-num">
              {progressState.rowsInserted.toLocaleString()}
            </span>
          </div>

          <div className="p-3 bg-[#181c27] rounded-lg border border-[#2a2e39]">
            <span className="text-[10px] font-bold text-slate-400 uppercase tracking-wider block mb-1">Chunk Dates</span>
            <span className="text-xs font-bold text-slate-200 truncate block">
              {progressState.chunkDateRange}
            </span>
          </div>
        </div>

        {/* Progress Percentage Bar */}
        <div className="space-y-1.5">
          <div className="flex justify-between items-center text-xs font-semibold">
            <span className="text-slate-300">Overall Progress</span>
            <span className="text-[#2962ff] font-mono-num font-bold">{progressState.progress}%</span>
          </div>
          <div className="w-full bg-[#181c27] rounded-full h-2.5 overflow-hidden border border-[#2a2e39]">
            <div
              className="bg-gradient-to-r from-[#2962ff] to-emerald-400 h-2.5 rounded-full transition-all duration-300"
              style={{ width: `${progressState.progress}%` }}
            />
          </div>
        </div>

        {/* Live Terminal Console Logs */}
        <div className="space-y-2">
          <div className="flex items-center justify-between text-xs text-slate-400">
            <span className="font-semibold flex items-center gap-1.5">
              <Terminal className="w-3.5 h-3.5 text-slate-400" />
              Live Console Output
            </span>
            <span className="text-[11px] font-mono text-slate-500">{progressState.logs.length} events logged</span>
          </div>

          <div
            ref={logTerminalRef}
            className="p-4 rounded-xl bg-[#0b0e14] border border-[#2a2e39] h-48 overflow-y-auto font-mono text-xs space-y-1.5 select-text shadow-inner"
          >
            {progressState.logs.length === 0 ? (
              <span className="text-slate-600 italic">No activity yet. Click "Fetch & Store Option Candles" to start collection...</span>
            ) : (
              progressState.logs.map((log, index) => (
                <div key={index} className="flex items-start gap-2.5 leading-relaxed">
                  <span className="text-slate-500 shrink-0 text-[11px] font-mono">[{log.time}]</span>
                  <span className={
                    log.type === 'SUCCESS' ? 'text-emerald-400 font-medium' :
                    log.type === 'CHUNK' ? 'text-blue-400 font-medium' :
                    log.type === 'ERROR' ? 'text-rose-400 font-bold' : 'text-slate-300'
                  }>
                    {log.message}
                  </span>
                </div>
              ))
            )}
          </div>
        </div>
      </div>

      {/* Collection Summary Card (Shown after completion) */}
      {summaryState && (
        <div className="p-6 rounded-xl border border-emerald-500/30 bg-[#131722] shadow-2xl space-y-4">
          <div className="flex items-center gap-2 pb-3 border-b border-[#2a2e39]">
            <CheckCircle2 className="w-5 h-5 text-emerald-400" />
            <h3 className="text-base font-bold text-slate-100">Collection Summary Report</h3>
          </div>

          <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-4">
            <div className="p-3 bg-[#181c27] rounded-lg border border-[#2a2e39]">
              <span className="text-[10px] font-bold text-slate-400 uppercase tracking-wider block mb-1">Selected Index</span>
              <span className="text-sm font-extrabold text-amber-400">{summaryState.selectedIndex}</span>
            </div>

            <div className="p-3 bg-[#181c27] rounded-lg border border-[#2a2e39]">
              <span className="text-[10px] font-bold text-slate-400 uppercase tracking-wider block mb-1">Selected Expiry</span>
              <span className="text-sm font-extrabold text-blue-400">{summaryState.selectedExpiry}</span>
            </div>

            <div className="p-3 bg-[#181c27] rounded-lg border border-[#2a2e39]">
              <span className="text-[10px] font-bold text-slate-400 uppercase tracking-wider block mb-1">Date Range</span>
              <span className="text-xs font-semibold text-slate-200">{summaryState.fromDate} to {summaryState.toDate}</span>
              <div className="text-[10px] font-semibold text-emerald-400 mt-0.5">{summaryState.numberOfDays} Days</div>
            </div>

            <div className="p-3 bg-[#181c27] rounded-lg border border-[#2a2e39]">
              <span className="text-[10px] font-bold text-slate-400 uppercase tracking-wider block mb-1">Total Chunks</span>
              <span className="text-sm font-extrabold text-slate-100 font-mono-num">{summaryState.totalChunks}</span>
            </div>

            <div className="p-3 bg-[#181c27] rounded-lg border border-[#2a2e39]">
              <span className="text-[10px] font-bold text-slate-400 uppercase tracking-wider block mb-1">Total API Calls</span>
              <span className="text-sm font-extrabold text-blue-400 font-mono-num">{summaryState.totalApiCalls}</span>
            </div>

            <div className="p-3 bg-[#181c27] rounded-lg border border-[#2a2e39]">
              <span className="text-[10px] font-bold text-slate-400 uppercase tracking-wider block mb-1">Total Rows Received</span>
              <span className="text-sm font-extrabold text-slate-100 font-mono-num">{summaryState.totalRowsReceived.toLocaleString()}</span>
            </div>

            <div className="p-3 bg-[#181c27] rounded-lg border border-[#2a2e39]">
              <span className="text-[10px] font-bold text-slate-400 uppercase tracking-wider block mb-1">Total Rows Inserted</span>
              <span className="text-sm font-extrabold text-emerald-400 font-mono-num">{summaryState.totalRowsInserted.toLocaleString()}</span>
            </div>

            <div className="p-3 bg-[#181c27] rounded-lg border border-[#2a2e39]">
              <span className="text-[10px] font-bold text-slate-400 uppercase tracking-wider block mb-1">Total Time Taken</span>
              <span className="text-sm font-extrabold text-purple-400 font-mono-num">{summaryState.totalTimeTaken}</span>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
