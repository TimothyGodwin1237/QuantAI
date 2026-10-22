import { useEffect, useRef } from 'react';
import { createChart, ColorType, TickMarkType } from 'lightweight-charts';
import { marketDate, marketTime, marketTimestamp } from '../services/marketTime';

export default function ChartView({ candles = [], focus }) {
  const container = useRef(null), series = useRef(null), volume = useRef(null), chart = useRef(null);
  const applied = useRef(0), first = useRef(null), markers = useRef([]);
  useEffect(() => {
    const instance = createChart(container.current, {
      height: 520, width: container.current.clientWidth,
      layout: { background: { type: ColorType.Solid, color: '#090D16' }, textColor: '#94a3b8' },
      grid: { vertLines: { color: '#192230' }, horzLines: { color: '#192230' } },
      timeScale: { timeVisible: true, secondsVisible: false, rightOffset: 5,
        tickMarkFormatter: (time, type) => type >= TickMarkType.Time ? marketTime(time * 1000) : marketDate(time * 1000).slice(5) },
      localization: { timeFormatter: time => marketTimestamp(time * 1000) },
    });
    chart.current = instance;
    series.current = instance.addCandlestickSeries({ upColor: '#10b981', downColor: '#f43f5e', borderVisible: false,
      wickUpColor: '#10b981', wickDownColor: '#f43f5e' });
    volume.current = instance.addHistogramSeries({ priceFormat: { type: 'volume' }, priceScaleId: 'volume' });
    instance.priceScale('volume').applyOptions({ scaleMargins: { top: .85, bottom: 0 } });
    instance.priceScale('right').applyOptions({ scaleMargins: { top: .1, bottom: .2 } });
    const resize = new ResizeObserver(() => instance.applyOptions({ width: container.current.clientWidth }));
    resize.observe(container.current);
    applied.current = 0; first.current = null; markers.current = [];
    return () => { resize.disconnect(); instance.remove(); chart.current = null; series.current = null; };
  }, []);
  useEffect(() => {
    if (!series.current) return;
    if (candles.length < applied.current || first.current !== candles[0]?.timestamp) {
      series.current.setData([]); volume.current.setData([]); series.current.setMarkers([]);
      applied.current = 0; markers.current = []; first.current = candles[0]?.timestamp;
    }
    const wasEmpty = applied.current === 0;
    for (let i = applied.current; i < candles.length; i++) {
      const c = candles[i], time = Math.floor(Date.parse(c.timestamp) / 1000);
      series.current.update({ time, open: c.open, high: c.high, low: c.low, close: c.close });
      volume.current.update({ time, value: c.volume, color: c.close >= c.open ? '#10b98155' : '#f43f5e55' });
      if (c.ai_signal !== 'NO_TRADE') markers.current.push({ time, position: c.ai_signal === 'CALL' ? 'belowBar' : 'aboveBar',
        color: c.ai_signal === 'CALL' ? '#10b981' : '#f43f5e', shape: c.ai_signal === 'CALL' ? 'arrowUp' : 'arrowDown', text: c.ai_signal });
    }
    applied.current = candles.length;
    series.current.setMarkers(markers.current);
    if (wasEmpty && candles.length) chart.current.timeScale().fitContent();
  }, [candles]);
  useEffect(() => {
    if (!focus || !chart.current) return;
    const index = candles.findIndex(c => c.timestamp === focus.timestamp);
    if (index < 0) return;
    chart.current.timeScale().setVisibleLogicalRange({ from: index - 25, to: index + 25 });
    const candle = candles[index];
    chart.current.setCrosshairPosition(candle.close, Math.floor(Date.parse(candle.timestamp) / 1000), series.current);
    container.current.scrollIntoView({ behavior: 'smooth', block: 'center' });
  }, [focus]);
  return <section className="border border-slate-800 rounded-xl overflow-hidden">
    <div className="flex justify-between px-4 py-2 bg-slate-900"><span>NIFTY | 1-minute candles | IST chart axis</span>
      <button onClick={() => chart.current?.timeScale().scrollToRealTime()} className="text-emerald-400">Follow latest</button></div>
    <div ref={container} />
    {focus && <div data-testid="focused-candle" className="p-3 text-sm text-emerald-300">Selected candle: {focus.timestamp} | {marketTimestamp(focus.timestamp)}</div>}
  </section>;
}
