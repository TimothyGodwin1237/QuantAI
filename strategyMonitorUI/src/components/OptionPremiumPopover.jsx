import React, { useState, useEffect, useRef, useMemo } from 'react';
import { createPortal } from 'react-dom';
import { 
  X, 
  TrendingUp, 
  TrendingDown, 
  Clock, 
  Calendar, 
  Activity, 
  AlertCircle, 
  RefreshCw, 
  Check 
} from 'lucide-react';
import OptionPremiumChart from './OptionPremiumChart';
import TradeProfitLoss from './TradeProfitLoss';
import { fetchOptionCandles } from '../services/api';
import { marketTime, marketTimestamp } from '../services/marketTime';

export default function OptionPremiumPopover({
  candle,
  premiumResult, premiumScenario,
  onClose
}) {
  const [activeTab,setActiveTab] = useState('chart');
  const defaultOptionType = candle?.ai_signal === 'PUT' ? 'PUT' : 'CALL';
  const [optionType, setOptionType] = useState(defaultOptionType); // Defaults to PUT if PUT row selected; CALL for CALL/NO_TRADE
  const [selectedOffset, setSelectedOffset] = useState(0); // -2, -1, 0, 1, 2 (0 = ATM)

  // Sync default option type if selected candle changes
  useEffect(() => {
    if (candle) {
      setOptionType(candle.ai_signal === 'PUT' ? 'PUT' : 'CALL');
      setSelectedOffset(0);
    }
  }, [candle?.timestamp, candle?.ai_signal]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [chartData, setChartData] = useState(null);
  const [hoveredCandle, setHoveredCandle] = useState(null);

  const dialogRef = useRef(null);
  const cacheRef = useRef(new Map());
  const abortControllerRef = useRef(null);

  // Close on Escape key press
  useEffect(() => {
    const handleKeyDown = (e) => {
      if (e.key === 'Escape') {
        onClose();
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [onClose]);

  // Calculate ATM Strike from selected index candle close price
  const strikeInterval = 50;
  const indexClose = candle ? Number(candle.close) : 0;
  const atmStrike = Math.round(indexClose / strikeInterval) * strikeInterval;

  // Dynamic strike calculation formula
  const getStrikePrice = (atm, offset, type, interval = 50) => {
    const direction = type === 'CALL' ? 1 : -1;
    return atm + offset * interval * direction;
  };

  const offsets = [-2, -1, 0, 1, 2];

  const strikeTabs = useMemo(() => {
    return offsets.map((offset) => {
      let label = 'ATM';
      let moneyness = 'ATM';
      if (offset < 0) {
        label = `ITM${offset}`; // ITM-2, ITM-1
        moneyness = 'ITM';
      } else if (offset > 0) {
        label = `OTM+${offset}`; // OTM+1, OTM+2
        moneyness = 'OTM';
      }

      return {
        offset,
        label,
        moneyness,
        strikePrice: getStrikePrice(atmStrike, offset, optionType, strikeInterval),
      };
    });
  }, [atmStrike, optionType]);

  const activeStrike = useMemo(() => {
    return getStrikePrice(atmStrike, selectedOffset, optionType, strikeInterval);
  }, [atmStrike, selectedOffset, optionType]);

  // Reset secondary strike selection to ATM (offset = 0) when switching CALL/PUT
  const handleOptionTypeChange = (newType) => {
    if (newType === optionType) return;
    setOptionType(newType);
    setSelectedOffset(0); // Reset to ATM
  };

  // Fetch Option Premium Candles from rawOptionCandles DB via API
  useEffect(() => {
    if (!candle || !candle.timestamp || !activeStrike) return;

    const cacheKey = `${optionType}_${activeStrike}_${candle.timestamp}`;
    if (cacheRef.current.has(cacheKey)) {
      setChartData(cacheRef.current.get(cacheKey));
      setError(null);
      setLoading(false);
      return;
    }

    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
    }
    const controller = new AbortController();
    abortControllerRef.current = controller;

    setLoading(true);
    setError(null);

    fetchOptionCandles(
      {
        symbol: 'NIFTY',
        option_type: optionType,
        strike: activeStrike,
        timestamp: candle.timestamp,
      },
      controller.signal
    )
      .then((res) => {
        if (!controller.signal.aborted) {
          cacheRef.current.set(cacheKey, res);
          setChartData(res);
          setLoading(false);
        }
      })
      .catch((err) => {
        if (!controller.signal.aborted) {
          console.error('[OptionPremiumDialog Fetch Error]', err);
          setError(err.message || 'Failed to load option candles');
          setLoading(false);
        }
      });

    return () => {
      controller.abort();
    };
  }, [candle?.timestamp, optionType, activeStrike]);

  if (!candle) return null;

  const currentMatchingCandle = chartData?.matching_candle;
  const displayExpiry = chartData?.expiry_date || 'Current Weekly';
  const displayContractName = `NIFTY ${activeStrike} ${optionType === 'CALL' ? 'CE' : 'PE'}`;
  const activeDisplayCandle = hoveredCandle || currentMatchingCandle;

  const dialogContent = (
    <div 
      className="fixed inset-0 z-[9999] flex items-center justify-center p-3 sm:p-5 md:p-6"
      role="dialog"
      aria-modal="true"
      aria-label="Option Premium Analysis Popover"
    >
      {/* Full-Screen Semi-transparent Backdrop Overlay */}
      <div 
        className="fixed inset-0 bg-slate-950/85 backdrop-blur-sm transition-opacity" 
        onClick={onClose}
        aria-hidden="true" 
      />

      {/* Centered Dialog Box */}
      <div
        ref={dialogRef}
        className="relative w-full max-w-[1440px] h-[90vh] max-h-[880px] min-h-[520px] bg-[#090D18] border border-cyan-500/40 rounded-2xl shadow-2xl shadow-black/95 flex flex-col overflow-hidden z-10 animate-in fade-in zoom-in-95 duration-150"
      >
        {/* Decorative Top Accent Glow Line */}
        <div className="absolute top-0 inset-x-0 h-[2px] bg-gradient-to-r from-transparent via-cyan-400 to-transparent pointer-events-none" />

        {/* ===================================================================== */}
        {/* 1. HEADER BAR */}
        {/* ===================================================================== */}
        <div className="px-5 py-3 border-b border-slate-800 bg-slate-950/90 flex items-center justify-between gap-4 shrink-0">
          <div className="flex items-center gap-3">
            <div className="w-8 h-8 rounded-lg bg-cyan-500/15 border border-cyan-400/30 flex items-center justify-center shadow-md shadow-cyan-950/50">
              <Activity className="w-4 h-4 text-cyan-400" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h3 id="option-premium-dialog-title" className="text-sm font-extrabold tracking-tight text-white uppercase font-sans">
                  Option Premium Analysis
                </h3>
                <span className="text-[10px] uppercase font-mono px-2 py-0.5 rounded-full bg-cyan-500/15 text-cyan-300 border border-cyan-500/30 font-bold">
                  Historical 1-Min OHLC
                </span>
              </div>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={onClose}
              className="p-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 active:scale-95 text-slate-400 hover:text-white border border-slate-700 transition-all cursor-pointer shadow-sm"
              aria-label="Close Popover"
              title="Close (Esc)"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>

        {/* ===================================================================== */}
        <div role="tablist" aria-label="Premium dialog views" className="flex gap-2 px-5 py-2 border-b border-slate-800">
          <button role="tab" aria-selected={activeTab==='chart'} className="px-4 py-2 rounded bg-slate-800" onClick={()=>setActiveTab('chart')}>Premium Chart</button>
          <button role="tab" aria-selected={activeTab==='pnl'} className="px-4 py-2 rounded bg-slate-800" onClick={()=>setActiveTab('pnl')}>Profit &amp; Loss</button>
        </div>
        {activeTab==='pnl' && <div role="tabpanel" aria-label="Profit & Loss" className="flex-1 overflow-auto"><TradeProfitLoss candle={candle} result={premiumResult} scenario={premiumScenario} /></div>}
        <div className={activeTab==='chart'?'flex flex-col flex-1 min-h-0':'hidden'}>
        {/* 2. CONTEXT STRIP: Selected Index Candle Information */}
        {/* ===================================================================== */}
        <div className="px-5 py-2.5 bg-slate-900/60 border-b border-slate-800 flex flex-wrap items-center justify-between gap-x-6 gap-y-2 text-xs shrink-0">
          <div className="flex flex-wrap items-center gap-x-5 gap-y-1">
            <span className="text-slate-400 flex items-center gap-1.5">
              <Clock className="w-3.5 h-3.5 text-cyan-400" />
              <span>Selected:</span>
              <strong className="text-white font-mono font-bold">
                {marketTimestamp(candle.timestamp)}
              </strong>
            </span>
            <span className="text-slate-600 hidden sm:inline">&bull;</span>
            <span className="text-slate-400 flex items-center gap-1.5">
              <span>Index Close:</span>
              <strong className="text-cyan-300 font-mono font-bold">
                {indexClose.toFixed(2)}
              </strong>
            </span>
            <span className="text-slate-600 hidden sm:inline">&bull;</span>
            <span className="text-slate-400 flex items-center gap-1.5">
              <span>Calculated ATM:</span>
              <strong className="text-emerald-400 font-mono font-bold">
                {atmStrike}
              </strong>
            </span>
            <span className="text-slate-600 hidden sm:inline">&bull;</span>
            <span className="text-slate-400 flex items-center gap-1.5">
              <span>Timeframe:</span>
              <span className="text-slate-200 font-mono font-semibold">1 Minute</span>
            </span>
          </div>

          <div className="text-[11px] text-slate-400 font-mono hidden md:flex items-center gap-2">
            <span className="w-1.5 h-1.5 rounded-full bg-emerald-400"></span>
            <span>rawOptionCandles DB Linked</span>
          </div>
        </div>

        {/* ===================================================================== */}
        {/* 3. TABS CONTROL BAR: 1st Level (CALL/PUT) & 2nd Level (5 Strike Tabs) */}
        {/* ===================================================================== */}
        <div className="px-5 py-2.5 bg-[#0A0E1A] border-b border-slate-800 flex flex-wrap items-center justify-between gap-3 shrink-0">
          
          {/* Level 1: OPTION TYPE (CALL CE | PUT PE) */}
          <div className="flex items-center gap-3">
            <span className="text-[11px] font-bold text-slate-400 uppercase tracking-wider font-sans shrink-0">
              Option Type:
            </span>
            <div 
              role="tablist" 
              aria-label="Option Type Selection" 
              className="inline-flex p-1 rounded-xl bg-slate-950 border border-slate-800 shadow-inner"
            >
              {/* CALL Tab */}
              <button
                type="button"
                role="tab"
                aria-selected={optionType === 'CALL'}
                onClick={() => handleOptionTypeChange('CALL')}
                className={`flex items-center gap-1.5 px-4 py-1.5 rounded-lg text-xs font-bold transition-all cursor-pointer ${
                  optionType === 'CALL'
                    ? 'bg-emerald-500 text-slate-950 shadow-md shadow-emerald-500/25'
                    : 'text-slate-400 hover:text-slate-200 hover:bg-slate-800/40'
                }`}
              >
                <TrendingUp className="w-3.5 h-3.5" />
                <span>CALL (CE)</span>
                {optionType === 'CALL' && <Check className="w-3 h-3 stroke-[3]" />}
              </button>

              {/* PUT Tab */}
              <button
                type="button"
                role="tab"
                aria-selected={optionType === 'PUT'}
                onClick={() => handleOptionTypeChange('PUT')}
                className={`flex items-center gap-1.5 px-4 py-1.5 rounded-lg text-xs font-bold transition-all cursor-pointer ${
                  optionType === 'PUT'
                    ? 'bg-rose-500 text-slate-950 shadow-md shadow-rose-500/25'
                    : 'text-slate-400 hover:text-slate-200 hover:bg-slate-800/40'
                }`}
              >
                <TrendingDown className="w-3.5 h-3.5" />
                <span>PUT (PE)</span>
                {optionType === 'PUT' && <Check className="w-3 h-3 stroke-[3]" />}
              </button>
            </div>
          </div>

          {/* Level 2: STRIKE SELECTION (ITM-2, ITM-1, ATM, OTM+1, OTM+2) */}
          <div className="flex items-center gap-2.5">
            <div className="flex items-center gap-2 shrink-0">
              <span className="text-[11px] font-bold text-slate-400 uppercase tracking-wider font-sans">
                Strike:
              </span>
              <div className="hidden lg:flex items-center gap-1.5 text-[9px] font-mono px-2 py-0.5 rounded-full bg-slate-950 border border-slate-800">
                <span className="text-amber-400 font-bold">ITM</span>
                <span className="text-slate-600">&bull;</span>
                <span className="text-cyan-300 font-bold">ATM</span>
                <span className="text-slate-600">&bull;</span>
                <span className="text-purple-400 font-bold">OTM</span>
              </div>
            </div>

            <div 
              role="tablist" 
              aria-label="Strike Selection Tabs"
              className="inline-flex p-1 rounded-xl bg-slate-950 border border-slate-800 shadow-inner gap-1"
            >
              {strikeTabs.map((tab) => {
                const isSelected = selectedOffset === tab.offset;
                const isItm = tab.moneyness === 'ITM';
                const isAtm = tab.moneyness === 'ATM';

                let styleClasses = '';
                if (isSelected) {
                  if (isItm) {
                    styleClasses = 'bg-gradient-to-r from-amber-400 to-amber-500 text-slate-950 font-bold shadow-md shadow-amber-500/30 ring-1 ring-amber-300';
                  } else if (isAtm) {
                    styleClasses = 'bg-gradient-to-r from-cyan-400 to-teal-400 text-slate-950 font-bold shadow-md shadow-cyan-500/30 ring-1 ring-cyan-200';
                  } else {
                    styleClasses = 'bg-gradient-to-r from-purple-500 to-indigo-500 text-white font-bold shadow-md shadow-purple-500/30 ring-1 ring-purple-300';
                  }
                } else {
                  if (isItm) {
                    styleClasses = 'bg-amber-950/25 text-amber-300 hover:bg-amber-900/35 border border-amber-500/35 font-medium';
                  } else if (isAtm) {
                    styleClasses = 'bg-cyan-950/30 text-cyan-300 hover:bg-cyan-900/40 border border-cyan-500/40 font-semibold';
                  } else {
                    styleClasses = 'bg-purple-950/25 text-purple-300 hover:bg-purple-900/35 border border-purple-500/35 font-medium';
                  }
                }

                return (
                  <button
                    key={tab.offset}
                    type="button"
                    role="tab"
                    aria-selected={isSelected}
                    onClick={() => setSelectedOffset(tab.offset)}
                    className={`flex flex-col items-center justify-center px-3 py-1 rounded-lg text-xs transition-all cursor-pointer min-w-[78px] ${styleClasses}`}
                  >
                    <span className="text-[10px] uppercase tracking-wider font-sans leading-tight">
                      {tab.label} {isSelected ? '✓' : ''}
                    </span>
                    <span className="font-mono text-xs font-bold leading-tight">
                      {tab.strikePrice}
                    </span>
                  </button>
                );
              })}
            </div>
          </div>

        </div>

        {/* ===================================================================== */}
        {/* 4. CONTRACT INFO BANNER */}
        {/* ===================================================================== */}
        <div className="px-5 py-2 bg-slate-950/90 border-b border-slate-800 flex items-center justify-between text-xs shrink-0">
          <div className="flex items-center gap-3 font-mono">
            <span className="text-white font-extrabold text-sm tracking-tight flex items-center gap-1.5">
              <span>{displayContractName}</span>
              <span className={`text-[10px] px-1.5 py-0.2 rounded font-sans uppercase font-bold ${
                optionType === 'CALL' ? 'bg-emerald-500/20 text-emerald-400' : 'bg-rose-500/20 text-rose-400'
              }`}>
                {optionType}
              </span>
            </span>
            <span className="text-slate-600">&bull;</span>
            <span className="text-slate-400 flex items-center gap-1">
              <Calendar className="w-3.5 h-3.5 text-slate-500" />
              <span>Expiry:</span>
              <strong className="text-slate-200">{displayExpiry}</strong>
            </span>
            <span className="text-slate-600">&bull;</span>
            <span className="text-slate-400">
              Candles in Session: <strong className="text-white">{chartData?.total_candles || 0}</strong>
            </span>
          </div>

          {loading && (
            <div className="flex items-center gap-2 text-cyan-400 text-xs font-mono animate-pulse">
              <RefreshCw className="w-3.5 h-3.5 animate-spin" />
              <span>Fetching Option Premium...</span>
            </div>
          )}
        </div>

        {/* ===================================================================== */}
        {/* 5. MAIN CHART AREA: TradingView Lightweight Charts */}
        {/* ===================================================================== */}
        <div className="flex-1 min-h-0 relative bg-[#070B14]">
          {error ? (
            <div className="absolute inset-0 flex flex-col items-center justify-center p-6 text-center">
              <div className="w-12 h-12 rounded-2xl bg-rose-500/10 border border-rose-500/30 flex items-center justify-center mb-3 text-rose-400">
                <AlertCircle className="w-6 h-6" />
              </div>
              <h4 className="text-sm font-bold text-white mb-1">Could not load option premium data</h4>
              <p className="text-xs text-slate-400 max-w-md">{error}</p>
              <button
                type="button"
                onClick={() => {
                  cacheRef.current.clear();
                  setSelectedOffset((s) => s);
                }}
                className="mt-4 px-3.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs font-semibold text-slate-200 border border-slate-700 transition-all cursor-pointer"
              >
                Retry
              </button>
            </div>
          ) : !loading && chartData && chartData.candles.length === 0 ? (
            <div className="absolute inset-0 flex flex-col items-center justify-center p-6 text-center">
              <p className="text-sm font-bold text-slate-300">No option candles recorded for {displayContractName}</p>
              <p className="text-xs text-slate-500 mt-1">This strike may have had no trades recorded in this session in rawOptionCandles.</p>
            </div>
          ) : (
            <OptionPremiumChart
              candles={chartData?.candles || []}
              selectedTimestamp={candle.timestamp}
              onHoverCandle={setHoveredCandle}
            />
          )}
        </div>

        {/* ===================================================================== */}
        {/* 6. FOOTER INSPECTION BAR */}
        {/* ===================================================================== */}
        <div className="px-5 py-2.5 border-t border-slate-800 bg-slate-950/95 flex flex-wrap items-center justify-between gap-4 text-xs shrink-0">
          <div className="flex flex-wrap items-center gap-x-5 gap-y-1 font-mono">
            <span className="text-slate-400 flex items-center gap-1.5">
              <span className={`w-2 h-2 rounded-full ${hoveredCandle ? 'bg-cyan-400 animate-pulse' : 'bg-emerald-400'}`}></span>
              <strong className="text-white">
                {hoveredCandle ? 'Hovered Candle' : 'Selected Candle'}:
              </strong>
              <span className="text-cyan-300">
                {activeDisplayCandle?.timestamp
                  ? marketTime(activeDisplayCandle.timestamp)
                  : activeDisplayCandle?.time
                  ? marketTime(activeDisplayCandle.time * 1000)
                  : marketTime(candle.timestamp)}
              </span>
            </span>

            {activeDisplayCandle ? (
              <>
                <span className="text-slate-400">
                  Open: <strong className="text-white">{activeDisplayCandle.open?.toFixed(2)}</strong>
                </span>
                <span className="text-slate-400">
                  High: <strong className="text-emerald-400">{activeDisplayCandle.high?.toFixed(2)}</strong>
                </span>
                <span className="text-slate-400">
                  Low: <strong className="text-rose-400">{activeDisplayCandle.low?.toFixed(2)}</strong>
                </span>
                <span className="text-slate-400">
                  Close: <strong className="text-cyan-300 font-bold">{activeDisplayCandle.close?.toFixed(2)}</strong>
                </span>
                {activeDisplayCandle.volume != null && (
                  <span className="text-slate-400">
                    Volume: <strong className="text-slate-200">{Number(activeDisplayCandle.volume).toLocaleString()}</strong>
                  </span>
                )}
              </>
            ) : (
              <span className="text-slate-500 italic">No option trade at exact index timestamp</span>
            )}
          </div>

          <div className="text-[11px] text-slate-500 font-sans hidden sm:block">
            Press <kbd className="px-1.5 py-0.5 rounded bg-slate-800 border border-slate-700 text-slate-300 font-mono text-[10px]">ESC</kbd> or click backdrop to close
          </div>
        </div>

        </div>
      </div>
    </div>
  );

  return typeof document !== 'undefined'
    ? createPortal(dialogContent, document.body)
    : dialogContent;
}
