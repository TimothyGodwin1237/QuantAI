export const DETAILED_TRACE_LIMIT = 1000;

export function appendCandleHistory(previous, incoming, traceLimit = DETAILED_TRACE_LIMIT) {
  const candles = previous.concat(incoming);
  // Preserve all prices, scores, and decisions for annual replays while bounding
  // large feature vectors. Trading signals always keep their detailed trace.
  const cutoff = Math.max(0, candles.length - traceLimit);
  for (let index = Math.max(0, previous.length - traceLimit); index < cutoff; index++) {
    const candle = candles[index];
    if (candle.ai_signal === 'NO_TRADE' && candle.pipeline_trace) {
      candles[index] = { ...candle, pipeline_trace: null, trace_retention: 'expired' };
    }
  }
  return candles;
}
