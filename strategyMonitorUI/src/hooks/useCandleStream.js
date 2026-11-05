import { useEffect, useRef, useState } from 'react';
import { socketUrl } from '../services/api';
import { appendCandleHistory } from '../services/candleHistory';

export function useCandleStream(mode) {
  const [candles, setCandles] = useState([]);
  const [status, setStatus] = useState({ state: 'connecting', processed: 0, total: 0 });
  const [connected, setConnected] = useState(false);
  const [error, setError] = useState(null);
  const [model, setModel] = useState(null);
  const [replay, setReplay] = useState(null);
  const [premium, setPremium] = useState(null);
  const [generation, setGeneration] = useState(0);
  const socket = useRef(null), resetStream = useRef(null);
  useEffect(() => {
    let active = true, queue = [], replayId = null, awaitingReset = false;
    let lastSequence = 0, lastTimestamp = -Infinity;
    const clear = () => {
      queue = []; lastSequence = 0; lastTimestamp = -Infinity;
      setCandles([]); setModel(null); setReplay(null); setError(null);
      setPremium(null);
      setStatus(previous => ({ ...previous, processed: 0, total: 0 }));
    };
    clear(); setConnected(false);
    setStatus({ state: 'connecting', processed: 0, total: 0 });
    const ws = new WebSocket(socketUrl(mode)); socket.current = ws;
    resetStream.current = () => { awaitingReset = true; clear(); setStatus({ state: 'resetting', processed: 0, total: 0 }); };
    const flush = () => {
      if (!active || !queue.length) return;
      const batch = queue; queue = [];
      setCandles(previous => appendCandleHistory(previous, batch.map(item => item.candle)));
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
        if (event.type === 'reset') {
          replayId = event.replay_id ?? null; awaitingReset = false; clear(); return;
        }
        if (awaitingReset || (replayId && event.replay_id && event.replay_id !== replayId)) return;
        if (event.type === 'candle') {
          const candle = event.candle, timestamp = Date.parse(candle?.timestamp);
          if (!Number.isFinite(timestamp) || ['open', 'high', 'low', 'close'].some(key => !Number.isFinite(candle?.[key]))
            || !['CALL', 'PUT', 'NO_TRADE'].includes(candle?.ai_signal)) {
            setError('Invalid candle received from the market stream.'); return;
          }
          // Closed candles are immutable. Ignore duplicate deliveries to keep both views aligned.
          if (timestamp <= lastTimestamp || (event.sequence != null && event.sequence <= lastSequence)) return;
          lastTimestamp = timestamp; lastSequence = event.sequence ?? lastSequence + 1;
          queue.push(event);
        }
        else if (event.type === 'ready') { setModel(event.model); setReplay(event); }
        else if (event.type === 'premium_progress') setPremium({state:'loading',...event});
        else if (event.type === 'premium_result') setPremium({state:'complete',result:event.result});
        else if (event.type === 'premium_error') setPremium({state:'error',message:event.message});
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
    return () => { active = false; clearInterval(timer); queue = []; resetStream.current = null; ws.close(); };
  }, [mode, generation]);
  const send = command => {
    if (socket.current?.readyState !== WebSocket.OPEN) { setError('Connect to the stream first.'); return; }
    setError(null);
    if (['reset', 'stop'].includes(command.action)) resetStream.current?.();
    socket.current.send(JSON.stringify(command));
  };
  return { candles, status, connected, error, model, replay, premium, send, reconnect: () => setGeneration(value => value + 1) };
}
