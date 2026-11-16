import { useEffect, useRef } from 'react';
import { ColorType, createChart, IChartApi, ISeriesApi, UTCTimestamp, Time, TickMarkType } from 'lightweight-charts';

type Candle = { timestamp: string; open: number; high: number; low: number; close: number };
export default function Chart({ candles, signals }: { candles: Candle[]; signals: any[] }) {
  const element = useRef<HTMLDivElement>(null);
  const chart = useRef<IChartApi | null>(null);
  const series = useRef<ISeriesApi<'Candlestick'> | null>(null);
  const initialized = useRef(false);
  useEffect(() => {
    if (!element.current) return;
    const c = createChart(element.current, {
      height: 370, layout: { background: { type: ColorType.Solid, color: '#0c1422' }, textColor: '#8397b1' },
      grid: { vertLines: { color: '#182437' }, horzLines: { color: '#182437' } },
      timeScale: { timeVisible: true, secondsVisible: false, borderColor: '#20304a',
        tickMarkFormatter: (time: Time, type: TickMarkType) => typeof time !== 'number' ? '' : type <= 2
          ? new Date(time * 1000).toLocaleDateString('en-IN', { timeZone: 'Asia/Kolkata', day: '2-digit', month: 'short' })
          : new Date(time * 1000).toLocaleTimeString('en-IN', { timeZone: 'Asia/Kolkata', hour: '2-digit', minute: '2-digit', hour12: false }) },
      rightPriceScale: { borderColor: '#20304a' },
      localization: { timeFormatter: (t: number) => new Date(t * 1000).toLocaleString('en-IN', { timeZone: 'Asia/Kolkata' }) },
    });
    chart.current = c;
    series.current = c.addCandlestickSeries({ upColor: '#2dd4a7', downColor: '#fb7185', borderVisible: false, wickUpColor: '#2dd4a7', wickDownColor: '#fb7185' });
    const resize = new ResizeObserver(() => c.applyOptions({ width: element.current?.clientWidth || 300 }));
    resize.observe(element.current);
    return () => { resize.disconnect(); c.remove(); chart.current = null; series.current = null; initialized.current = false; };
  }, []);
  useEffect(() => {
    const byTime = new Map(candles.map(c => [c.timestamp, c]));
    const rows = [...byTime.values()].sort((a, b) => Date.parse(a.timestamp) - Date.parse(b.timestamp));
    series.current?.setData(rows.map(c => ({ time: Math.floor(Date.parse(c.timestamp) / 1000) as UTCTimestamp, open: c.open, high: c.high, low: c.low, close: c.close })));
    const times = new Set(rows.map(c => Date.parse(c.timestamp)));
    const markers = signals.filter(s => times.has(Date.parse(s.data.timestamp))).map(s => ({
      time: Math.floor(Date.parse(s.data.timestamp) / 1000) as UTCTimestamp,
      position: s.side === 'CALL' ? 'belowBar' as const : 'aboveBar' as const,
      color: s.side === 'CALL' ? '#2dd4a7' : '#fb7185', shape: s.side === 'CALL' ? 'arrowUp' as const : 'arrowDown' as const, text: s.side,
    })).sort((a, b) => Number(a.time) - Number(b.time));
    series.current?.setMarkers(markers);
    if (rows.length && !initialized.current) { chart.current?.timeScale().fitContent(); initialized.current = true; }
  }, [candles, signals]);
  return <div className="chart" ref={element} aria-label="Live NIFTY completed candle chart"/>;
}
