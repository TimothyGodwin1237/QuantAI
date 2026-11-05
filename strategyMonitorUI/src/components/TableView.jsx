import React, { useState, useMemo } from 'react';
import { marketDate, marketTimestamp } from '../services/marketTime';
import { 
  Search, 
  Filter, 
  ChevronLeft, 
  ChevronRight, 
  ArrowUpDown, 
  ArrowUpRight, 
  ArrowDownRight, 
  Clock, 
  Calendar, 
  Cpu, 
  Database, 
  ChevronDown, 
  ChevronUp, 
  Zap,
  TrendingUp,
  TrendingDown,
  Layers,
  ExternalLink,
  Activity
} from 'lucide-react';
import OptionPremiumPopover from './OptionPremiumPopover';

export default function TableView({ premiumResult, premiumScenario, candles = [], dailySummaries = [], aiModelMeta, onSelectCandle, selectedTimestamp, compact = false }) {
  // Granularity Mode Toggle: 'CANDLE' (1-min) or 'DAY' (Daily aggregated)
  const [tableGranularity, setTableGranularity] = useState('CANDLE'); // 'CANDLE' or 'DAY'

  const [filterSignal, setFilterSignal] = useState('ALL'); // ALL, CALL, PUT, SIGNALS_ONLY
  const [searchTerm, setSearchTerm] = useState('');
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(50);
  const [sortOrder, setSortOrder] = useState('desc'); // asc or desc
  const [showLogicGuide, setShowLogicGuide] = useState(false);
  const [activeCandleTimestamp, setActiveCandleTimestamp] = useState(null);
  const [premiumPopoverCandle, setPremiumPopoverCandle] = useState(null);

  // Compute local daily aggregated list if dailySummaries from backend is empty
  const computedDays = useMemo(() => {
    if (dailySummaries && dailySummaries.length > 0) {
      return dailySummaries;
    }

    const map = new Map();
    for (const c of candles) {
      const dayKey = marketDate(c.timestamp);
      if (!map.has(dayKey)) {
        map.set(dayKey, {
          date: dayKey,
          totalCandles: 0,
          open: c.open,
          high: c.high,
          low: c.low,
          close: c.close,
          volume: 0,
          callCount: 0,
          putCount: 0,
          noTradeCount: 0,
          totalSignals: 0,
          signals: [],
        });
      }
      const day = map.get(dayKey);
      day.totalCandles++;
      day.close = c.close;
      if (c.high > day.high) day.high = c.high;
      if (c.low < day.low) day.low = c.low;
      day.volume += Number(c.volume) || 0;

      if (c.ai_signal === 'CALL') {
        day.callCount++;
        day.totalSignals++;
        day.signals.push({ time: c.timestamp, signal: 'CALL', price: c.close, move_score: c.move_score, call_score: c.call_score });
      } else if (c.ai_signal === 'PUT') {
        day.putCount++;
        day.totalSignals++;
        day.signals.push({ time: c.timestamp, signal: 'PUT', price: c.close, move_score: c.move_score, call_score: c.call_score });
      } else {
        day.noTradeCount++;
      }
    }

    return Array.from(map.values()).map((d) => ({
      ...d,
      priceChange: parseFloat((d.close - d.open).toFixed(2)),
      priceChangePct: d.open > 0 ? parseFloat((((d.close - d.open) / d.open) * 100).toFixed(2)) : 0,
    }));
  }, [candles, dailySummaries]);

  // Filtered Daily Summaries for Day View
  const filteredDailyList = useMemo(() => {
    let result = [...computedDays];

    // Filter by signals
    if (filterSignal === 'CALL') {
      result = result.filter((d) => d.callCount > 0);
    } else if (filterSignal === 'PUT') {
      result = result.filter((d) => d.putCount > 0);
    } else if (filterSignal === 'SIGNALS_ONLY') {
      result = result.filter((d) => d.totalSignals > 0);
    }

    // Search term
    if (searchTerm.trim()) {
      const term = searchTerm.toLowerCase();
      result = result.filter(
        (d) =>
          d.date.toLowerCase().includes(term) ||
          String(d.close).includes(term) ||
          (d.signals && d.signals.some((s) => s.signal.toLowerCase().includes(term)))
      );
    }

    if (sortOrder === 'desc') {
      result.reverse();
    }

    return result;
  }, [computedDays, filterSignal, searchTerm, sortOrder]);

  // Filtered Candle-wise List for Candle View
  const filteredCandles = useMemo(() => {
    let result = [...candles];

    // Signal filter
    if (filterSignal === 'CALL') {
      result = result.filter((c) => c.ai_signal === 'CALL');
    } else if (filterSignal === 'PUT') {
      result = result.filter((c) => c.ai_signal === 'PUT');
    } else if (filterSignal === 'SIGNALS_ONLY') {
      result = result.filter((c) => c.ai_signal === 'CALL' || c.ai_signal === 'PUT');
    }

    // Search term
    if (searchTerm.trim()) {
      const term = searchTerm.toLowerCase();
      result = result.filter(
        (c) =>
          c.timestamp.toLowerCase().includes(term) ||
          marketTimestamp(c.timestamp).toLowerCase().includes(term) ||
          String(c.close).includes(term) ||
          c.ai_signal.toLowerCase().includes(term) ||
          (c.signal_source && c.signal_source.toLowerCase().includes(term)) ||
          (c.decision_reason && c.decision_reason.toLowerCase().includes(term))
      );
    }

    if (sortOrder === 'desc') {
      result.reverse();
    }

    return result;
  }, [candles, filterSignal, searchTerm, sortOrder]);

  // Pagination for Candle View
  const totalCandlePages = Math.max(1, Math.ceil(filteredCandles.length / pageSize));
  const currentCandlePage = Math.min(page, totalCandlePages);

  const paginatedCandles = useMemo(() => {
    if (pageSize === -1) return filteredCandles;
    const start = (currentCandlePage - 1) * pageSize;
    return filteredCandles.slice(start, start + pageSize);
  }, [filteredCandles, currentCandlePage, pageSize]);

  // Format Helpers
  const formatTimestamp = (ts) => {
    try {
      return marketTimestamp(ts);
    } catch {
      return ts;
    }
  };

  const formatDayDate = (dateStr) => {
    try {
      const [year, month, day] = dateStr.split('-');
      const d = new Date(Date.UTC(year, month - 1, day));
      const weekday = d.toLocaleDateString('en-US', { weekday: 'short', timeZone: 'UTC' });
      return { date: dateStr, weekday };
    } catch {
      return { date: dateStr, weekday: '' };
    }
  };

  const handleDrilldownToDay = (dateStr) => {
    setTableGranularity('CANDLE');
    setSearchTerm(dateStr);
    setPage(1);
  };

  const totalCalls = candles.filter((c) => c.ai_signal === 'CALL').length;
  const totalPuts = candles.filter((c) => c.ai_signal === 'PUT').length;
  const totalNoTrade = candles.filter((c) => c.ai_signal === 'NO_TRADE').length;

  return (
    <div className={`${compact ? 'monitor-table-compact' : ''} bg-slate-900/90 border border-slate-800 rounded-2xl overflow-hidden shadow-2xl backdrop-blur-md`}>
      
      {/* Top Header: Granularity Mode Switcher [ Candle View ] vs [ Day View ] */}
      <div className="p-4 sm:p-5 border-b border-slate-800 bg-slate-950/60 flex flex-col md:flex-row items-start md:items-center justify-between gap-4">
        
        {/* Left: Mode Title & Granularity Switch */}
        <div className="flex flex-col sm:flex-row sm:items-center gap-3.5">
          <div className="text-xs font-semibold text-slate-300 uppercase tracking-wider flex items-center gap-1.5">
            <Layers className="w-4 h-4 text-emerald-400" />
            <span>Table Granularity:</span>
          </div>

          {/* Segmented Button: Candle View vs Day View */}
          <div 
            id="table-granularity-toggle"
            role="group" 
            aria-label="Table Granularity Selector"
            className="inline-flex p-1 rounded-xl bg-slate-950 border border-slate-800 shadow-inner"
          >
            {/* Candle View (1-min) Button */}
            <button
              id="granularity-candle-view"
              type="button"
              onClick={() => { setTableGranularity('CANDLE'); setPage(1); }}
              className={`flex items-center gap-2 px-3.5 py-1.5 rounded-lg text-xs font-bold transition-all cursor-pointer ${
                tableGranularity === 'CANDLE'
                  ? 'bg-emerald-500 text-slate-950 shadow-md shadow-emerald-500/20'
                  : 'text-slate-400 hover:text-slate-200 hover:bg-slate-800/40'
              }`}
            >
              <Clock className="w-3.5 h-3.5" />
              <span>Candle View (1-Min)</span>
              <span className={`text-[10px] px-1.5 py-0.2 rounded font-mono ${
                tableGranularity === 'CANDLE' ? 'bg-slate-950/20 text-slate-950 font-bold' : 'bg-slate-800 text-slate-400'
              }`}>
                {candles.length}
              </span>
            </button>

            {/* Day View (Daily Summary) Button */}
            <button
              id="granularity-day-view"
              type="button"
              onClick={() => { setTableGranularity('DAY'); setPage(1); }}
              className={`flex items-center gap-2 px-3.5 py-1.5 rounded-lg text-xs font-bold transition-all cursor-pointer ${
                tableGranularity === 'DAY'
                  ? 'bg-emerald-500 text-slate-950 shadow-md shadow-emerald-500/20'
                  : 'text-slate-400 hover:text-slate-200 hover:bg-slate-800/40'
              }`}
            >
              <Calendar className="w-3.5 h-3.5" />
              <span>Day View (Daily Summary)</span>
              <span className={`text-[10px] px-1.5 py-0.2 rounded font-mono ${
                tableGranularity === 'DAY' ? 'bg-slate-950/20 text-slate-950 font-bold' : 'bg-slate-800 text-slate-400'
              }`}>
                {computedDays.length} days
              </span>
            </button>
          </div>
        </div>

        {/* Right: Quick Signal Breakdown & Logic Guide Button */}
        <div className="flex items-center gap-2 text-xs">
          <div className="hidden lg:flex items-center gap-2 px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-800 text-[11px] font-mono">
            <span className="text-emerald-400 font-semibold">{totalCalls} CALL</span>
            <span className="text-slate-600">&bull;</span>
            <span className="text-rose-400 font-semibold">{totalPuts} PUT</span>
            <span className="text-slate-600">&bull;</span>
            <span className="text-slate-400">{totalNoTrade} NO_TRADE</span>
          </div>

          <button
            type="button"
            onClick={() => setShowLogicGuide(!showLogicGuide)}
            className="flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-slate-800/60 hover:bg-slate-800 border border-slate-700/80 text-slate-300 hover:text-white transition-all cursor-pointer text-xs"
          >
            <Cpu className="w-3.5 h-3.5 text-cyan-400" />
            <span>{showLogicGuide ? 'Hide Logic' : 'Signal Origin Logic'}</span>
            {showLogicGuide ? <ChevronUp className="w-3 h-3" /> : <ChevronDown className="w-3 h-3" />}
          </button>
        </div>

      </div>

      {showLogicGuide && <div className="p-4 text-xs bg-slate-950 text-slate-300">
        <p>Computed by the shared closed-candle pipeline — {aiModelMeta?.modelRunId || candles.at(-1)?.model_name || 'Waiting for model'}</p>
        <p>MOVE → {aiModelMeta?.policy?.move_threshold ?? '?'} → CALL → {aiModelMeta?.policy?.call_threshold?.toFixed(3) ?? '?'} → PUT → {aiModelMeta?.policy?.put_threshold?.toFixed(3) ?? '?'}</p>
        <p>Direction margin → {aiModelMeta?.policy?.minimum_direction_margin ?? '?'} → Cooldown {aiModelMeta?.policy?.cooldown_bars ?? '?'} bars. Unavailable features produce NO_TRADE.</p>
      </div>}

      {/* Table Filters & Search Toolbar */}
      <div className="p-4 border-b border-slate-800 flex flex-col md:flex-row items-stretch md:items-center justify-between gap-3 bg-slate-950/40">
        
        {/* Signal Filters */}
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="text-xs font-semibold text-slate-400 mr-1 flex items-center gap-1">
            <Filter className="w-3.5 h-3.5" /> Filter:
          </span>
          
          <button
            type="button"
            onClick={() => { setFilterSignal('ALL'); setPage(1); }}
            className={`px-3 py-1.5 rounded-lg text-xs font-semibold transition-all cursor-pointer ${
              filterSignal === 'ALL'
                ? 'bg-slate-700 text-white shadow-sm'
                : 'bg-slate-800/60 text-slate-400 hover:text-slate-200'
            }`}
          >
            All {tableGranularity === 'DAY' ? `Days (${computedDays.length})` : `Candles (${candles.length})`}
          </button>

          <button
            type="button"
            onClick={() => { setFilterSignal('SIGNALS_ONLY'); setPage(1); }}
            className={`px-3 py-1.5 rounded-lg text-xs font-semibold transition-all cursor-pointer ${
              filterSignal === 'SIGNALS_ONLY'
                ? 'bg-cyan-500/20 text-cyan-300 border border-cyan-500/40 shadow-sm'
                : 'bg-slate-800/60 text-slate-400 hover:text-slate-200'
            }`}
          >
            Days with Signals ({computedDays.filter((d) => d.totalSignals > 0).length})
          </button>

          <button
            type="button"
            onClick={() => { setFilterSignal('CALL'); setPage(1); }}
            className={`flex items-center gap-1 px-3 py-1.5 rounded-lg text-xs font-semibold transition-all cursor-pointer ${
              filterSignal === 'CALL'
                ? 'bg-emerald-500/20 text-emerald-300 border border-emerald-500/40 shadow-sm'
                : 'bg-slate-800/60 text-emerald-400/80 hover:text-emerald-300'
            }`}
          >
            <ArrowUpRight className="w-3 h-3 text-emerald-400" />
            CALL Days ({computedDays.filter((d) => d.callCount > 0).length})
          </button>

          <button
            type="button"
            onClick={() => { setFilterSignal('PUT'); setPage(1); }}
            className={`flex items-center gap-1 px-3 py-1.5 rounded-lg text-xs font-semibold transition-all cursor-pointer ${
              filterSignal === 'PUT'
                ? 'bg-rose-500/20 text-rose-300 border border-rose-500/40 shadow-sm'
                : 'bg-slate-800/60 text-rose-400/80 hover:text-rose-300'
            }`}
          >
            <ArrowDownRight className="w-3 h-3 text-rose-400" />
            PUT Days ({computedDays.filter((d) => d.putCount > 0).length})
          </button>
        </div>

        {/* Search & Sort */}
        <div className="flex items-center gap-2.5">
          <div className="relative flex-1 sm:w-64">
            <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              placeholder={tableGranularity === 'DAY' ? 'Search date (e.g. 2024-08)...' : 'Search time, price, origin...'}
              value={searchTerm}
              onChange={(e) => { setSearchTerm(e.target.value); setPage(1); }}
              className="w-full pl-8 pr-3 py-1.5 rounded-lg bg-slate-950/80 border border-slate-700/80 text-xs text-white placeholder-slate-500 focus:outline-none focus:ring-1 focus:ring-emerald-500 font-mono-nums"
            />
          </div>

          <button
            type="button"
            onClick={() => setSortOrder(sortOrder === 'asc' ? 'desc' : 'asc')}
            className="flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs text-slate-300 font-medium transition-all cursor-pointer"
            title="Toggle Sort Order"
          >
            <ArrowUpDown className="w-3 h-3 text-slate-400" />
            <span className="uppercase text-[10px]">{sortOrder}</span>
          </button>
        </div>

      </div>

      {/* ========================================================================= */}
      {/* VIEW 1: DAY VIEW (DAILY AGGREGATED TABLE) */}
      {/* ========================================================================= */}
      {tableGranularity === 'DAY' ? (
        <div className="overflow-x-auto max-h-[580px] overflow-y-auto">
          <table className="w-full text-left border-collapse text-xs">
            <thead className="bg-[#0B0F19] sticky top-0 z-20 border-b border-slate-800 shadow-sm text-slate-400 uppercase tracking-wider font-semibold">
              <tr>
                <th className="py-3 px-4 font-mono">Day / Date</th>
                <th className="py-3 px-3 text-center">No. of Signals</th>
                <th className="py-3 px-3 text-center">CALL Signals</th>
                <th className="py-3 px-3 text-center">PUT Signals</th>
                <th className="py-3 px-3 text-center">NO_TRADE</th>
                <th className="py-3 px-3 font-mono text-right">Total Candles</th>
                <th className="py-3 px-3 font-mono text-right">Day Open</th>
                <th className="py-3 px-3 font-mono text-right">Day High</th>
                <th className="py-3 px-3 font-mono text-right">Day Low</th>
                <th className="py-3 px-3 font-mono text-right">Day Close</th>
                <th className="py-3 px-3 text-right">Net Return</th>
                <th className="py-3 px-4">Signals Fired on Day</th>
                <th className="py-3 px-3 text-center">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60 font-mono-nums">
              {filteredDailyList.length === 0 ? (
                <tr>
                  <td colSpan="13" className="py-12 text-center text-slate-400">
                    No days found matching your filter criteria.
                  </td>
                </tr>
              ) : (
                filteredDailyList.map((d) => {
                  const hasSignals = d.totalSignals > 0;
                  const isBullish = d.close >= d.open;
                  const { date, weekday } = formatDayDate(d.date);

                  return (
                    <tr
                      key={d.date}
                      className={`transition-colors hover:bg-slate-800/40 ${
                        hasSignals ? 'bg-slate-900/60 border-l-2 border-cyan-500' : ''
                      }`}
                    >
                      {/* Day / Date */}
                      <td className="py-3 px-4 whitespace-nowrap">
                        <div className="flex items-center gap-2">
                          <span className="font-bold text-white font-mono">{date}</span>
                          <span className="text-[10px] px-1.5 py-0.5 rounded bg-slate-800 text-slate-400 font-sans uppercase">
                            {weekday}
                          </span>
                        </div>
                      </td>

                      {/* No. of Signals */}
                      <td className="py-3 px-3 text-center">
                        {hasSignals ? (
                          <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-cyan-500/20 text-cyan-300 border border-cyan-500/30 font-bold text-xs">
                            <Zap className="w-3 h-3 text-amber-400" />
                            {d.totalSignals} signals
                          </span>
                        ) : (
                          <span className="text-slate-500 text-xs">0</span>
                        )}
                      </td>

                      {/* CALL Count */}
                      <td className="py-3 px-3 text-center">
                        {d.callCount > 0 ? (
                          <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-emerald-500/20 text-emerald-400 border border-emerald-500/40 font-bold text-xs">
                            <ArrowUpRight className="w-3 h-3" />
                            {d.callCount} CALL
                          </span>
                        ) : (
                          <span className="text-slate-600">0</span>
                        )}
                      </td>

                      {/* PUT Count */}
                      <td className="py-3 px-3 text-center">
                        {d.putCount > 0 ? (
                          <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-rose-500/20 text-rose-400 border border-rose-500/40 font-bold text-xs">
                            <ArrowDownRight className="w-3 h-3" />
                            {d.putCount} PUT
                          </span>
                        ) : (
                          <span className="text-slate-600">0</span>
                        )}
                      </td>

                      {/* NO_TRADE Count */}
                      <td className="py-3 px-3 text-center text-slate-400 text-xs font-mono">
                        {d.noTradeCount.toLocaleString()}
                      </td>

                      {/* Total Candles */}
                      <td className="py-3 px-3 text-right text-slate-300 font-mono text-xs">
                        {d.totalCandles.toLocaleString()}
                      </td>

                      {/* Day Open */}
                      <td className="py-3 px-3 text-right text-slate-300">
                        {d.open.toFixed(2)}
                      </td>

                      {/* Day High */}
                      <td className="py-3 px-3 text-right text-slate-300">
                        {d.high.toFixed(2)}
                      </td>

                      {/* Day Low */}
                      <td className="py-3 px-3 text-right text-slate-300">
                        {d.low.toFixed(2)}
                      </td>

                      {/* Day Close */}
                      <td className={`py-3 px-3 text-right font-semibold ${
                        isBullish ? 'text-emerald-400' : 'text-rose-400'
                      }`}>
                        {d.close.toFixed(2)}
                      </td>

                      {/* Net Return */}
                      <td className="py-3 px-3 text-right whitespace-nowrap">
                        <span className={`inline-flex items-center gap-0.5 font-bold ${
                          isBullish ? 'text-emerald-400' : 'text-rose-400'
                        }`}>
                          {isBullish ? '+' : ''}{d.priceChangePct.toFixed(2)}%
                        </span>
                      </td>

                      {/* Signals Fired on Day Timeline Chips */}
                      <td className="py-3 px-4">
                        {d.signals && d.signals.length > 0 ? (
                          <div className="flex flex-wrap gap-1 max-w-xs">
                            {d.signals.map((sig, sIdx) => {
                              const timeStr = sig.time.split('T')[1]?.substring(0, 5) || '';
                              const isCall = sig.signal === 'CALL';
                              return (
                                <span
                                  key={sIdx}
                                  className={`text-[10px] px-1.5 py-0.5 rounded border font-mono whitespace-nowrap ${
                                    isCall
                                      ? 'bg-emerald-950/40 text-emerald-300 border-emerald-500/30'
                                      : 'bg-rose-950/40 text-rose-300 border-rose-500/30'
                                  }`}
                                  title={`Signal: ${sig.signal} @ ${sig.price} at ${sig.time}`}
                                >
                                  {isCall ? '▲' : '▼'} {timeStr} {sig.signal} @ {sig.price?.toFixed(0)}
                                </span>
                              );
                            })}
                          </div>
                        ) : (
                          <span className="text-slate-600 text-[11px] font-sans italic">No signals on this day</span>
                        )}
                      </td>

                      {/* Action: Drilldown */}
                      <td className="py-3 px-3 text-center whitespace-nowrap">
                        <button
                          type="button"
                          onClick={() => handleDrilldownToDay(d.date)}
                          className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 hover:text-white text-[11px] font-sans font-medium transition-all cursor-pointer"
                          title="View 1-minute candles for this day"
                        >
                          <span>View 1m</span>
                          <ExternalLink className="w-3 h-3 text-slate-400" />
                        </button>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      ) : (
        /* ========================================================================= */
        /* VIEW 2: CANDLE VIEW (1-MINUTE DETAIL TABLE) */
        /* ========================================================================= */
        <div className="overflow-x-auto max-h-[580px] overflow-y-auto">
          <table className="w-full text-left border-collapse text-xs">
            <thead className="bg-[#0B0F19] sticky top-0 z-20 border-b border-slate-800 shadow-sm text-slate-400 uppercase tracking-wider font-semibold">
              <tr>
                <th className="py-3 px-4 font-mono">Timestamp</th>
                <th className="py-3 px-3 font-mono text-right">Open</th>
                <th className="py-3 px-3 font-mono text-right">High</th>
                <th className="py-3 px-3 font-mono text-right">Low</th>
                <th className="py-3 px-3 font-mono text-right">Close</th>
                <th className="py-3 px-3 font-mono text-right">Volume</th>
                <th className="py-3 px-4 text-center">AI Signal</th>
                <th className="py-3 px-4">Signal Origin</th>
                <th className="py-3 px-4">Decision Reasoning &amp; Scores</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60 font-mono-nums">
              {paginatedCandles.length === 0 ? (
                <tr>
                  <td colSpan="9" className="py-12 text-center text-slate-400">
                    No candles found matching your filter criteria.
                  </td>
                </tr>
              ) : (
                paginatedCandles.map((c, idx) => {
                  const isCall = c.ai_signal === 'CALL';
                  const isPut = c.ai_signal === 'PUT';
                  const isBullishCandle = c.close >= c.open;
                  const isSelected = (selectedTimestamp && selectedTimestamp === c.timestamp) || (activeCandleTimestamp === c.timestamp);

                  return (
                    <tr
                      key={c.timestamp || idx}
                      tabIndex={0}
                      aria-label={`Show candle ${c.timestamp} on chart`}
                      title="Open this candle on the chart"
                      onClick={() => { onSelectCandle?.(c); setActiveCandleTimestamp(c.timestamp); }}
                      onKeyDown={e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onSelectCandle?.(c); setActiveCandleTimestamp(c.timestamp); } }}
                      style={{ cursor: 'pointer' }}
                      className={`transition-all ${
                        isSelected
                          ? 'bg-cyan-950/60 border-l-[3px] border-cyan-400 shadow-[inset_0_0_0_1px_rgba(34,211,238,0.3)] ring-1 ring-cyan-400/20'
                          : isCall
                          ? 'bg-emerald-950/30 border-l-2 border-emerald-500 hover:bg-emerald-950/50'
                          : isPut
                          ? 'bg-rose-950/30 border-l-2 border-rose-500 hover:bg-rose-950/50'
                          : 'hover:bg-slate-800/40'
                      }`}
                    >
                      {/* Timestamp & View Premiums Button */}
                      <td className="py-2.5 px-4 text-slate-300 font-mono text-[11px] whitespace-nowrap">
                        <div className="flex items-center gap-2">
                          {isSelected && (
                            <button
                              type="button"
                              onClick={(e) => {
                                e.stopPropagation();
                                setPremiumPopoverCandle(c);
                              }}
                              className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-[10px] font-bold tracking-wide uppercase bg-gradient-to-r from-cyan-400 to-teal-400 hover:from-cyan-300 hover:to-teal-300 text-slate-950 shadow-md shadow-cyan-500/30 transition-all hover:scale-105 active:scale-95 cursor-pointer font-sans shrink-0 ring-1 ring-cyan-200"
                              title="Open Option Premium Analysis Popover"
                            >
                              <Activity className="w-3 h-3" />
                              <span>View Premiums</span>
                            </button>
                          )}
                          <span className={isSelected ? 'text-cyan-300 font-semibold' : ''}>
                            {formatTimestamp(c.timestamp)}
                          </span>
                        </div>
                      </td>

                      {/* Open */}
                      <td className="py-2.5 px-3 text-right text-slate-300">
                        {c.open.toFixed(2)}
                      </td>

                      {/* High */}
                      <td className="py-2.5 px-3 text-right text-slate-300">
                        {c.high.toFixed(2)}
                      </td>

                      {/* Low */}
                      <td className="py-2.5 px-3 text-right text-slate-300">
                        {c.low.toFixed(2)}
                      </td>

                      {/* Close */}
                      <td className={`py-2.5 px-3 text-right font-semibold ${
                        isBullishCandle ? 'text-emerald-400' : 'text-rose-400'
                      }`}>
                        {c.close.toFixed(2)}
                      </td>

                      {/* Volume */}
                      <td className="py-2.5 px-3 text-right text-slate-400 text-[11px]">
                        {c.volume ? Number(c.volume).toLocaleString() : '—'}
                      </td>

                      {/* AI Signal Badge */}
                      <td className="py-2.5 px-4 text-center whitespace-nowrap">
                        {isCall && (
                          <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-emerald-500/20 text-emerald-400 border border-emerald-500/40 text-[11px] font-bold shadow-sm animate-pulse-subtle">
                            <ArrowUpRight className="w-3 h-3" />
                            CALL
                          </span>
                        )}
                        {isPut && (
                          <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-rose-500/20 text-rose-400 border border-rose-500/40 text-[11px] font-bold shadow-sm animate-pulse-subtle">
                            <ArrowDownRight className="w-3 h-3" />
                            PUT
                          </span>
                        )}
                        {!isCall && !isPut && (
                          <span className="inline-block px-2 py-0.5 rounded bg-slate-800/80 text-slate-400 text-[10px] font-mono">
                            NO_TRADE
                          </span>
                        )}
                      </td>

                      <td className="py-2.5 px-4 text-xs text-cyan-300">Computed inference</td>
                      <td className="py-2.5 px-4 text-xs text-slate-400">
                        <div>{c.reason?.replaceAll('_', ' ')}</div>
                        <div>Move: {c.move_score?.toFixed(3) ?? '?'} · Call: {c.call_score?.toFixed(3) ?? '?'} · Put: {c.put_score?.toFixed(3) ?? '?'}</div>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      )}

      {/* Pagination Footer (Candle View) */}
      {tableGranularity === 'CANDLE' && (
        <div className="p-4 border-t border-slate-800/80 bg-slate-950/60 flex flex-col sm:flex-row items-center justify-between gap-3 text-xs text-slate-400">
          <div className="flex items-center gap-2">
            <span>Rows per page:</span>
            <select
              value={pageSize}
              onChange={(e) => {
                setPageSize(Number(e.target.value));
                setPage(1);
              }}
              className="px-2 py-1 rounded bg-slate-900 border border-slate-700 text-xs text-slate-200 cursor-pointer"
            >
              <option value={50}>50</option>
              <option value={100}>100</option>
              <option value={250}>250</option>
              <option value={-1}>All ({filteredCandles.length})</option>
            </select>
            <span className="text-slate-400 font-mono-nums">
              Showing {filteredCandles.length > 0 ? (currentCandlePage - 1) * (pageSize === -1 ? filteredCandles.length : pageSize) + 1 : 0} to{' '}
              {pageSize === -1 ? filteredCandles.length : Math.min(currentCandlePage * pageSize, filteredCandles.length)} of {filteredCandles.length} candles
            </span>
          </div>

          {pageSize !== -1 && totalCandlePages > 1 && (
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                disabled={currentCandlePage <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                className="p-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 disabled:opacity-30 disabled:cursor-not-allowed text-slate-300 transition-all cursor-pointer"
              >
                <ChevronLeft className="w-4 h-4" />
              </button>
              <span className="font-mono-nums px-2">
                Page {currentCandlePage} of {totalCandlePages}
              </span>
              <button
                type="button"
                disabled={currentCandlePage >= totalCandlePages}
                onClick={() => setPage((p) => Math.min(totalCandlePages, p + 1))}
                className="p-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 disabled:opacity-30 disabled:cursor-not-allowed text-slate-300 transition-all cursor-pointer"
              >
                <ChevronRight className="w-4 h-4" />
              </button>
            </div>
          )}
        </div>
      )}

      {/* Day View Footer Summary */}
      {tableGranularity === 'DAY' && (
        <div className="p-3.5 border-t border-slate-800/80 bg-slate-950/60 flex items-center justify-between text-xs text-slate-400">
          <div>
            Showing <strong className="text-white font-mono">{filteredDailyList.length}</strong> trading days in selected backtest window.
          </div>
          <div className="font-mono text-[11px] text-slate-400">
            Click <span className="text-emerald-400 font-bold">&quot;View 1m&quot;</span> on any day to inspect its 1-minute candle breakdown.
          </div>
        </div>
      )}

      {/* Option Premium Analysis Popover */}
      {premiumPopoverCandle && (
        <OptionPremiumPopover
          candle={premiumPopoverCandle} premiumResult={premiumResult} premiumScenario={premiumScenario}
          onClose={() => setPremiumPopoverCandle(null)}
        />
      )}

    </div>
  );
}
