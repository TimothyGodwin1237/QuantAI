import React, { useEffect, useRef, useState } from 'react';
import { createChart, ColorType } from 'lightweight-charts';
import { Maximize2, Zap, ArrowUpRight, ArrowDownRight, Layers, Eye, RefreshCw } from 'lucide-react';

export default function ChartView({ candles = [] }) {
  const chartContainerRef = useRef(null);
  const chartInstanceRef = useRef(null);
  const candlestickSeriesRef = useRef(null);
  const volumeSeriesRef = useRef(null);

  const [hoveredData, setHoveredData] = useState(null);
  const [showVolume, setShowVolume] = useState(true);
  const [selectedSignal, setSelectedSignal] = useState(null);

  // Extract signals for quick jump bar
  const signalsList = React.useMemo(() => {
    return candles.filter((c) => c.ai_signal === 'CALL' || c.ai_signal === 'PUT');
  }, [candles]);

  useEffect(() => {
    if (!chartContainerRef.current || candles.length === 0) return;

    // Clear any previous chart DOM children
    chartContainerRef.current.innerHTML = '';

    const container = chartContainerRef.current;
    const chart = createChart(container, {
      width: container.clientWidth,
      height: 520,
      layout: {
        background: { type: ColorType.Solid, color: '#090D16' },
        textColor: '#94A3B8',
        fontSize: 12,
        fontFamily: "'JetBrains Mono', 'Inter', monospace",
      },
      grid: {
        vertLines: { color: 'rgba(255, 255, 255, 0.04)' },
        horzLines: { color: 'rgba(255, 255, 255, 0.04)' },
      },
      crosshair: {
        mode: 0, // Normal crosshair
        vertLine: {
          color: 'rgba(16, 185, 129, 0.4)',
          width: 1,
          style: 2, // Dashed
          labelBackgroundColor: '#10B981',
        },
        horzLine: {
          color: 'rgba(16, 185, 129, 0.4)',
          width: 1,
          style: 2,
          labelBackgroundColor: '#10B981',
        },
      },
      rightPriceScale: {
        borderColor: 'rgba(255, 255, 255, 0.08)',
        scaleMargins: {
          top: 0.1,
          bottom: 0.22,
        },
      },
      timeScale: {
        borderColor: 'rgba(255, 255, 255, 0.08)',
        timeVisible: true,
        secondsVisible: false,
      },
    });

    chartInstanceRef.current = chart;

    // 1. Candlestick Series
    const candlestickSeries = chart.addCandlestickSeries({
      upColor: '#10B981',
      downColor: '#F43F5E',
      borderVisible: false,
      wickUpColor: '#10B981',
      wickDownColor: '#F43F5E',
    });
    candlestickSeriesRef.current = candlestickSeries;

    // 2. Volume Series
    const volumeSeries = chart.addHistogramSeries({
      color: '#334155',
      priceFormat: {
        type: 'volume',
      },
      priceScaleId: '', // Overlay on the same scale
      scaleMargins: {
        top: 0.82,
        bottom: 0,
      },
    });
    volumeSeriesRef.current = volumeSeries;

    // Prepare sorted, deduplicated data for lightweight-charts
    const candleData = [];
    const volumeData = [];
    const markers = [];
    const seenTimes = new Set();

    for (const c of candles) {
      const unixTime = Math.floor(new Date(c.timestamp).getTime() / 1000);
      if (seenTimes.has(unixTime) || isNaN(unixTime)) continue;
      seenTimes.add(unixTime);

      const openNum = Number(c.open) || 0;
      const highNum = Number(c.high) || 0;
      const lowNum = Number(c.low) || 0;
      const closeNum = Number(c.close) || 0;
      const volNum = Number(c.volume) || 0;

      candleData.push({
        time: unixTime,
        open: openNum,
        high: highNum,
        low: lowNum,
        close: closeNum,
      });

      const isUp = closeNum >= openNum;
      volumeData.push({
        time: unixTime,
        value: volNum,
        color: isUp ? 'rgba(16, 185, 129, 0.35)' : 'rgba(244, 63, 94, 0.35)',
      });

      // Markers for AI signals
      if (c.ai_signal === 'CALL') {
        markers.push({
          time: unixTime,
          position: 'belowBar',
          color: '#10B981',
          shape: 'arrowUp',
          text: 'CALL',
          size: 2,
        });
      } else if (c.ai_signal === 'PUT') {
        markers.push({
          time: unixTime,
          position: 'aboveBar',
          color: '#F43F5E',
          shape: 'arrowDown',
          text: 'PUT',
          size: 2,
        });
      }
    }

    candlestickSeries.setData(candleData);
    volumeSeries.setData(volumeData);
    candlestickSeries.setMarkers(markers);

    // Crosshair move listener for tooltip data
    chart.subscribeCrosshairMove((param) => {
      if (!param || !param.time || !param.seriesPrices) {
        setHoveredData(null);
        return;
      }

      const priceData = param.seriesPrices.get(candlestickSeries);
      if (!priceData) {
        setHoveredData(null);
        return;
      }

      const unixTime = param.time;
      const matchedCandle = candles.find(
        (c) => Math.floor(new Date(c.timestamp).getTime() / 1000) === unixTime
      );

      setHoveredData({
        time: new Date(unixTime * 1000).toUTCString().replace('GMT', 'UTC'),
        open: priceData.open,
        high: priceData.high,
        low: priceData.low,
        close: priceData.close,
        volume: matchedCandle?.volume || 0,
        signal: matchedCandle?.ai_signal || 'NO_TRADE',
        move_score: matchedCandle?.move_score,
        call_score: matchedCandle?.call_score,
      });
    });

    chart.timeScale().fitContent();

    // Resize Observer for responsive container width
    const handleResize = () => {
      if (chartContainerRef.current && chartInstanceRef.current) {
        chartInstanceRef.current.applyOptions({
          width: chartContainerRef.current.clientWidth,
        });
      }
    };

    window.addEventListener('resize', handleResize);

    return () => {
      window.removeEventListener('resize', handleResize);
      chart.remove();
    };
  }, [candles]);

  // Jump to specific signal timestamp
  const handleJumpToSignal = (signal) => {
    setSelectedSignal(signal);
    if (!chartInstanceRef.current) return;
    const unixTime = Math.floor(new Date(signal.timestamp).getTime() / 1000);
    const rangeSpan = 60 * 30; // 30 candles window around signal
    chartInstanceRef.current.timeScale().setVisibleRange({
      from: unixTime - rangeSpan,
      to: unixTime + rangeSpan,
    });
  };

  const handleResetZoom = () => {
    if (chartInstanceRef.current) {
      chartInstanceRef.current.timeScale().fitContent();
      setSelectedSignal(null);
    }
  };

  const defaultLastCandle = candles.length > 0 ? candles[candles.length - 1] : null;

  return (
    <div className="bg-slate-900/90 border border-slate-800 rounded-2xl overflow-hidden shadow-2xl backdrop-blur-md">
      
      {/* Chart Top Bar & Realtime Crosshair Metrics */}
      <div className="p-4 border-b border-slate-800 bg-slate-950/60 flex flex-col md:flex-row md:items-center justify-between gap-3">
        
        {/* Dynamic Legend / Hover Data */}
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs font-mono-nums">
          <div className="text-slate-400 font-sans font-semibold flex items-center gap-1.5">
            <span className="w-2 h-2 rounded-full bg-emerald-400"></span>
            NIFTY 1M:
          </div>

          {hoveredData ? (
            <>
              <span className="text-slate-400">{hoveredData.time}</span>
              <span className="text-slate-300">O: <strong className="text-white">{hoveredData.open?.toFixed(2)}</strong></span>
              <span className="text-slate-300">H: <strong className="text-white">{hoveredData.high?.toFixed(2)}</strong></span>
              <span className="text-slate-300">L: <strong className="text-white">{hoveredData.low?.toFixed(2)}</strong></span>
              <span className="text-slate-300">C: <strong className={hoveredData.close >= hoveredData.open ? 'text-emerald-400' : 'text-rose-400'}>{hoveredData.close?.toFixed(2)}</strong></span>
              {hoveredData.signal !== 'NO_TRADE' && (
                <span className={`px-2 py-0.5 rounded text-[11px] font-bold ${
                  hoveredData.signal === 'CALL' ? 'bg-emerald-500/20 text-emerald-400 border border-emerald-500/30' : 'bg-rose-500/20 text-rose-400 border border-rose-500/30'
                }`}>
                  AI: {hoveredData.signal}
                </span>
              )}
            </>
          ) : defaultLastCandle ? (
            <>
              <span className="text-slate-400">Latest Close:</span>
              <span className="text-emerald-400 font-bold text-sm">{defaultLastCandle.close?.toFixed(2)}</span>
              <span className="text-slate-500 text-[11px]">Hover chart for candle crosshair details</span>
            </>
          ) : null}
        </div>

        {/* Chart View Controls */}
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={handleResetZoom}
            className="flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 text-xs font-medium transition-all cursor-pointer"
            title="Reset Chart Zoom / Fit to Content"
          >
            <Maximize2 className="w-3.5 h-3.5" />
            <span>Fit Chart</span>
          </button>
        </div>

      </div>

      {/* Main Lightweight Charts Canvas Container */}
      <div className="relative">
        <div 
          ref={chartContainerRef} 
          className="w-full h-[520px] bg-[#090D16]"
        />

        {/* Floating Signal Legend */}
        <div className="absolute bottom-4 left-4 z-10 flex items-center gap-3 px-3 py-1.5 rounded-xl bg-slate-950/80 border border-slate-800 text-[11px] text-slate-400 backdrop-blur-md shadow-lg pointer-events-none">
          <div className="flex items-center gap-1">
            <span className="w-2.5 h-2.5 rounded-sm bg-emerald-500"></span>
            <span>Bullish Candle</span>
          </div>
          <div className="flex items-center gap-1">
            <span className="w-2.5 h-2.5 rounded-sm bg-rose-500"></span>
            <span>Bearish Candle</span>
          </div>
          <div className="flex items-center gap-1 text-emerald-400 font-semibold">
            ▲ CALL Marker
          </div>
          <div className="flex items-center gap-1 text-rose-400 font-semibold">
            ▼ PUT Marker
          </div>
        </div>
      </div>

      {/* Interactive Signal Jump Bar */}
      {signalsList.length > 0 && (
        <div className="p-3.5 border-t border-slate-800 bg-slate-950/40">
          <div className="flex items-center justify-between mb-2">
            <span className="text-xs font-semibold text-slate-400 flex items-center gap-1.5">
              <Zap className="w-3.5 h-3.5 text-amber-400" />
              AI Signal Markers ({signalsList.length} events) — Click to Focus:
            </span>
            <span className="text-[11px] text-slate-400 font-mono">
              Auto-zoom into candle
            </span>
          </div>
          
          <div className="flex flex-wrap gap-2 max-h-24 overflow-y-auto">
            {signalsList.map((sig, idx) => {
              const isCall = sig.ai_signal === 'CALL';
              const isSelected = selectedSignal?.timestamp === sig.timestamp;
              const timeFormatted = new Date(sig.timestamp).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
              const dateFormatted = sig.timestamp.split('T')[0];

              return (
                <button
                  key={sig.timestamp || idx}
                  type="button"
                  onClick={() => handleJumpToSignal(sig)}
                  className={`text-xs px-2.5 py-1 rounded-lg border transition-all flex items-center gap-1.5 font-mono cursor-pointer ${
                    isSelected
                      ? isCall
                        ? 'bg-emerald-500 text-slate-950 font-bold border-emerald-400 shadow-md'
                        : 'bg-rose-500 text-slate-950 font-bold border-rose-400 shadow-md'
                      : isCall
                      ? 'bg-emerald-950/40 text-emerald-300 border-emerald-500/30 hover:bg-emerald-500/20'
                      : 'bg-rose-950/40 text-rose-300 border-rose-500/30 hover:bg-rose-500/20'
                  }`}
                >
                  {isCall ? (
                    <ArrowUpRight className="w-3 h-3" />
                  ) : (
                    <ArrowDownRight className="w-3 h-3" />
                  )}
                  <span>{sig.ai_signal}</span>
                  <span className="opacity-70 text-[10px]">{dateFormatted} {timeFormatted}</span>
                  <span className="font-bold">@{sig.close.toFixed(0)}</span>
                </button>
              );
            })}
          </div>
        </div>
      )}

    </div>
  );
}
