import { useEffect, useRef, useState } from 'react';
import { socketUrl } from '../services/api';

export function useCandleStream(mode) {
  const [candles, setCandles] = useState([]);
  const [status, setStatus] = useState({ state: 'connecting', processed: 0, total: 0 });
  const [connected, setConnected] = useState(false);
  const [error, setError] = useState(null);
  const [model, setModel] = useState(null);
  const [generation, setGeneration] = useState(0);
  const socket = useRef(null), queue = useRef([]);
  useEffect(() => {
    let active = true;
    queue.current = []; setCandles([]); setModel(null); setError(null); setConnected(false);
    setStatus({ state: 'connecting', processed: 0, total: 0 });
    const ws = new WebSocket(socketUrl(mode)); socket.current = ws;
    const flush = () => {
      if (!active || !queue.current.length) return;
      const batch = queue.current; queue.current = [];
      setCandles(previous => previous.concat(batch.map(item => item.candle)));
      const last = batch.at(-1);
      setStatus(previous => ({ ...previous, processed: last.sequence ?? previous.processed + batch.length,
        total: last.total ?? previous.total }));
    };
    const timer = setInterval(flush, 150);
    ws.onopen = () => { if (active) setConnected(true); };
    ws.onmessage = ({ data }) => {
      if (!active) return;
      try {
        const event = JSON.parse(data);
        if (event.type === 'candle') queue.current.push(event);
        else if (event.type === 'reset') { queue.current = []; setCandles([]); setModel(null); setError(null); }
        else if (event.type === 'ready') setModel(event.model);
        else if (event.type === 'status') { flush(); setStatus(previous => ({ ...previous, ...event })); }
        else if (event.type === 'error') setError(event.message);
      } catch { setError('Invalid market stream message'); }
    };
    ws.onerror = () => { if (active) setError('Cannot connect to the market stream on port 3002.'); };
    ws.onclose = () => {
      if (!active) return;
      flush(); setConnected(false); setStatus(previous => ({ ...previous, state: 'disconnected' }));
      setError('Stream disconnected. Reconnect and press Play to start a new replay.');
    };
    return () => { active = false; clearInterval(timer); queue.current = []; ws.close(); };
  }, [mode, generation]);
  const send = command => {
    if (socket.current?.readyState !== WebSocket.OPEN) { setError('Connect to the stream first.'); return; }
    setError(null); socket.current.send(JSON.stringify(command));
    if (command.action === 'stop') { queue.current = []; setCandles([]); setModel(null); }
  };
  return { candles, status, connected, error, model, send, reconnect: () => setGeneration(value => value + 1) };
}
