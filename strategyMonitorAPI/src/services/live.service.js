const { CandlePipeline } = require('./candle-pipeline');
const { loadWarmup } = require('./candles.repository');

class LiveService {
  constructor() { this.clients = new Set(); this.chain = Promise.resolve(); this.pipeline = null; }
  subscribe(ws) {
    this.clients.add(ws); ws.on('close', () => this.clients.delete(ws));
    ws.send(JSON.stringify({ type: 'status', state: 'waiting_for_closed_candles' }));
  }
  ingest(candles) {
    const task = this.chain.then(async () => {
      if (!this.pipeline) {
        const seed = await loadWarmup(new Date(candles[0].timestamp).toISOString());
        this.pipeline = new CandlePipeline(undefined, { requireApproved: true });
        try { await this.pipeline.init(seed); }
        catch (error) { this.close(); throw error; }
      }
      const results = await this.pipeline.processClosedCandles(candles);
      for (const candle of results) {
        // Let socket writes drain between detailed Python traces in a batch.
        await new Promise(resolve => setImmediate(resolve));
        for (const ws of this.clients) {
        if (ws.readyState === 1 && ws.bufferedAmount < 1024 * 1024) ws.send(JSON.stringify({ type: 'candle', candle }));
        else if (ws.readyState === 1) ws.close(1013, 'Live subscriber too slow; reconnect');
        }
      }
      return results;
    });
    this.chain = task.catch(() => {});
    return task;
  }
  close() { this.pipeline?.close(); this.pipeline = null; }
}
module.exports = new LiveService();
