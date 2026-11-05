import { useEffect, useRef } from 'react';
import { createChart, ColorType, TickMarkType } from 'lightweight-charts';
import { marketDate, marketTime, marketTimestamp } from '../services/marketTime';

export default function OptionPremiumChart({
  candles = [],
  selectedTimestamp = null,
  onHoverCandle = null
}) {
  const containerRef = useRef(null);
  const chartRef = useRef(null);
  const seriesRef = useRef(null);
  const volumeRef = useRef(null);

  useEffect(() => {
    if (!containerRef.current) return;

    const chart = createChart(containerRef.current, {
      height: containerRef.current.clientHeight || 420,
      width: containerRef.current.clientWidth || 800,
      layout: {
        background: { type: ColorType.Solid, color: '#070B14' },
        textColor: '#94a3b8',
        fontSize: 11,
      },
      grid: {
        vertLines: { color: 'rgba(255, 255, 255, 0.04)' },
        horzLines: { color: 'rgba(255, 255, 255, 0.04)' },
      },
      timeScale: {
        timeVisible: true,
        secondsVisible: false,
        rightOffset: 8,
        barSpacing: 8,
        minBarSpacing: 3,
        tickMarkFormatter: (time, type) =>
          type >= TickMarkType.Time ? marketTime(time * 1000) : marketDate(time * 1000).slice(5),
      },
      localization: {
        timeFormatter: (time) => marketTimestamp(time * 1000),
        priceFormatter: (price) => `₹${price.toFixed(2)}`,
      },
      crosshair: {
        vertLine: {
          color: 'rgba(6, 182, 212, 0.5)',
          width: 1,
          style: 3, // dashed
          labelBackgroundColor: '#0e7490',
        },
        horzLine: {
          color: 'rgba(6, 182, 212, 0.5)',
          width: 1,
          style: 3,
          labelBackgroundColor: '#0e7490',
        },
      },
    });

    chartRef.current = chart;

    const candleSeries = chart.addCandlestickSeries({
      upColor: '#10b981',
      downColor: '#f43f5e',
      borderVisible: false,
      wickUpColor: '#10b981',
      wickDownColor: '#f43f5e',
      priceFormat: {
        type: 'price',
        precision: 2,
        minMove: 0.05,
      },
    });
    seriesRef.current = candleSeries;

    const volumeSeries = chart.addHistogramSeries({
      priceFormat: { type: 'volume' },
      priceScaleId: 'volume',
    });
    volumeRef.current = volumeSeries;

    chart.priceScale('volume').applyOptions({
      scaleMargins: { top: 0.82, bottom: 0 },
    });
    chart.priceScale('right').applyOptions({
      scaleMargins: { top: 0.1, bottom: 0.2 },
    });

    // Crosshair subscription for live inspection of hovered candle
    chart.subscribeCrosshairMove((param) => {
      if (!onHoverCandle) return;
      if (
        !param ||
        !param.time ||
        !param.seriesData ||
        !param.seriesData.get(candleSeries)
      ) {
        onHoverCandle(null);
        return;
      }
      const data = param.seriesData.get(candleSeries);
      const volData = param.seriesData.get(volumeSeries);
      onHoverCandle({
        time: param.time,
        open: data.open,
        high: data.high,
        low: data.low,
        close: data.close,
        volume: volData ? volData.value : null,
      });
    });

    const resizeObserver = new ResizeObserver(() => {
      if (containerRef.current && chartRef.current) {
        chartRef.current.applyOptions({
          width: containerRef.current.clientWidth,
          height: containerRef.current.clientHeight,
        });
      }
    });
    resizeObserver.observe(containerRef.current);

    return () => {
      resizeObserver.disconnect();
      chart.remove();
      chartRef.current = null;
      seriesRef.current = null;
      volumeRef.current = null;
    };
  }, []);

  // Update data and highlight matching candle
  useEffect(() => {
    if (!seriesRef.current || !volumeRef.current || !candles.length) return;

    // Deduplicate and sort candles chronologically by timestamp
    const sorted = [...candles]
      .filter((c) => c && c.timestamp && !isNaN(Date.parse(c.timestamp)))
      .sort((a, b) => new Date(a.timestamp).getTime() - new Date(b.timestamp).getTime());

    // Deduplicate exact timestamps
    const uniqueMap = new Map();
    for (const c of sorted) {
      const sec = Math.floor(new Date(c.timestamp).getTime() / 1000);
      uniqueMap.set(sec, c);
    }

    const candleData = [];
    const volumeData = [];
    const markers = [];

    const targetSec = selectedTimestamp
      ? Math.floor(new Date(selectedTimestamp).getTime() / 1000)
      : null;

    let matchFound = false;

    for (const [sec, c] of uniqueMap.entries()) {
      candleData.push({
        time: sec,
        open: c.open,
        high: c.high,
        low: c.low,
        close: c.close,
      });

      volumeData.push({
        time: sec,
        value: c.volume || 0,
        color: c.close >= c.open ? 'rgba(16, 185, 129, 0.4)' : 'rgba(244, 63, 94, 0.4)',
      });

      if (targetSec && sec === targetSec) {
        matchFound = true;
        markers.push({
          time: sec,
          position: 'aboveBar',
          color: '#22d3ee',
          shape: 'arrowDown',
          text: 'SELECTED',
          size: 2,
        });
      }
    }

    seriesRef.current.setData(candleData);
    volumeRef.current.setData(volumeData);
    seriesRef.current.setMarkers(markers);

    // If matching candle found, focus visible logical range on it
    if (chartRef.current && matchFound && targetSec) {
      const matchIndex = candleData.findIndex((d) => d.time === targetSec);
      if (matchIndex >= 0) {
        chartRef.current.timeScale().setVisibleLogicalRange({
          from: Math.max(0, matchIndex - 35),
          to: Math.min(candleData.length - 1, matchIndex + 35),
        });
        const matchCandle = candleData[matchIndex];
        chartRef.current.setCrosshairPosition(matchCandle.close, targetSec, seriesRef.current);
      }
    } else if (chartRef.current && candleData.length > 0) {
      chartRef.current.timeScale().fitContent();
    }
  }, [candles, selectedTimestamp]);

  return <div ref={containerRef} className="w-full h-full min-h-[360px]" />;
}

