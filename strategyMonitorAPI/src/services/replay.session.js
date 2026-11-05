const { randomUUID } = require('node:crypto');
const { CandlePipeline } = require('./candle-pipeline');
const { resolveModel } = require('./signals.service');
const repository = require('./candles.repository');
const SPEEDS = [1, 5, 10, 50, 'max'];
const MAX_INFERENCE_BATCH = 1024;
function speedDelay(speed) {
  if (!SPEEDS.includes(speed)) throw new Error('Speed must be 1, 5, 10, 50, or max');
  return speed === 'max' ? 0 : 60000 / speed;
}

class ReplaySession {
  constructor(socket, dependencies = {}) {
    this.socket = socket;
    this.repository = dependencies.repository || repository;
    this.createPipeline = dependencies.createPipeline || (modelId => new CandlePipeline(modelId));
    this.epoch = 0; this.id = randomUUID(); this.state = 'idle'; this.speed = 50; this.position = 0;
    this.rows = []; this.pending = []; this.timer = null; this.busy = false;
    this.prepared = false;
    this.signals = []; this.premiumBusy = false; this.premiumResult = null;
  }
  send(type, body = {}) {
    if (this.socket.readyState === 1) this.socket.send(JSON.stringify({ type, replay_id: this.id, ...body }));
  }
  status() { this.send('status', { state: this.state, speed: this.speed, processed: this.position, total: this.rows.length, capabilities: {premium_simulation:true} }); }
  stop(notify = true) {
    this.epoch++; clearTimeout(this.timer); this.timer = null;
    this.pipeline?.close(); this.pipeline = null; this.busy = false; this.prepared = false;
    this.rows = []; this.pending = []; this.position = 0; this.state = 'idle';
    this.signals = []; this.premiumBusy = false; this.premiumResult = null;
    if (notify) { this.id = randomUUID(); this.send('reset'); this.status(); }
  }
  async start(input) {
    const range = this.repository.parseRange(input);
    const selected = input.model_id ? resolveModel(input.model_id) : null;
    const supported = selected?.supported_replay || (selected?.offline_only
      ? { from_date: `${selected.evaluation_year}-01-01`, to_date: `${selected.evaluation_year}-12-31` } : null);
    if (supported && (input.from_date < supported.from_date || input.to_date > supported.to_date))
      throw new Error(`Selected model supports only ${supported.from_date} through ${supported.to_date} replay dates`);
    const speed = input.speed ?? this.speed; speedDelay(speed);
    this.stop(false); this.id = randomUUID(); this.speed = speed; this.state = 'preparing';
    this.range = { from_date: input.from_date, to_date: input.to_date };
    const epoch = this.epoch;
    this.send('reset'); this.status();
    try {
      const [rows, seed] = await Promise.all([this.repository.loadRange(range), this.repository.loadWarmup(range.from)]);
      if (epoch !== this.epoch) return;
      this.rows = rows;
      const pipeline = this.createPipeline(input.model_id);
      this.pipeline = pipeline;
      await pipeline.init(seed);
      if (epoch !== this.epoch) return;
      this.prepared = true;
      this.modelInfo = pipeline.model;
      this.send('ready', { model: pipeline.model, total: rows.length,
        calendar: this.repository.calendarSummary?.(seed, range.from),
        warmup_candles: seed.length, clock: '1x = 60 seconds per minute candle; market closures skipped' });
      if (this.state !== 'paused') this.state = 'playing';
      this.status(); this.schedule(0);
    } catch (error) { if (epoch === this.epoch) this.fail(error); }
  }
  fail(error) { this.stop(false); this.state = 'error'; this.send('error', { message: error.message }); this.status(); }
  command(input) {
    if (!input || typeof input !== 'object' || Array.isArray(input)) throw new Error('Provide a playback command object');
    if (input.action === 'premium_simulation') return this.simulatePremium(input.settings);
    if (input.action === 'play') {
      if (this.state === 'paused') { this.state = 'playing'; this.status(); this.schedule(0); }
      else if (this.state !== 'playing' && this.state !== 'preparing') return this.start(input);
    } else if (input.action === 'pause') {
      if (['playing', 'preparing'].includes(this.state)) { this.state = 'paused'; clearTimeout(this.timer); this.status(); }
    } else if (input.action === 'speed') {
      speedDelay(input.speed); this.speed = input.speed; this.status();
      clearTimeout(this.timer); this.schedule(0);
    } else if (input.action === 'stop' || input.action === 'reset') this.stop();
    else throw new Error('Unknown playback command');
  }
  async simulatePremium(settings) {
    if (this.state !== 'complete') throw new Error('Complete the candle replay before calculating premium outcomes.');
    if (this.premiumBusy) return;
    const risk = require('./premium-simulation').riskSettings(settings);
    if (this.premiumResult && JSON.stringify(this.premiumResult.settings) === JSON.stringify(risk)) { this.send('premium_result', { result: this.premiumResult }); return; }
    const epoch = this.epoch; this.premiumBusy = true;
    this.send('premium_progress', { processed: 0, total: this.signals.length });
    try {
      const result = await require('./premium-simulation').simulate(this.signals, this.range, {
        settings:risk,
        cancelled: () => epoch !== this.epoch,
        progress: data => { if (epoch === this.epoch) this.send('premium_progress', data); }
      });
      if (epoch !== this.epoch) return;
      this.premiumResult = { ...result, model: this.modelInfo, replay_id: this.id,
        replay_candles: this.rows.length, calculated_at: new Date().toISOString() };
      this.send('premium_result', { result: this.premiumResult });
    } catch (error) { if (epoch === this.epoch) this.send('premium_error', { message: error.message }); }
    finally { if (epoch === this.epoch) this.premiumBusy = false; }
  }
  schedule(delay) {
    if (this.state !== 'playing' || this.busy || !this.prepared || !this.pipeline) return;
    clearTimeout(this.timer);
    this.timer = setTimeout(() => this.pump(), delay);
  }
  async pump() {
    if (this.state !== 'playing' || this.busy || !this.prepared) return;
    if (this.socket.bufferedAmount > 1024 * 1024) { this.schedule(20); return; }
    const epoch = this.epoch;
    this.busy = true;
    try {
      if (!this.pending.length && this.position < this.rows.length) {
        // At paced speeds, only the next minute enters inference. Max speed uses
        // bounded causal batches, preserving per-candle ordering and cooldown state.
        // Delivery remains 128 frames per pump so pause/backpressure stay responsive.
        const size = this.speed === 'max' ? MAX_INFERENCE_BATCH : 1;
        const batch = this.rows.slice(this.position, this.position + size);
        const processed = await this.pipeline.processClosedCandles(batch);
        if (epoch !== this.epoch) return;
        if (!Array.isArray(processed) || processed.length !== batch.length) throw new Error('Inference did not return every replay candle');
        this.pending = processed;
      }
      // Real-time and replay share inference; only this clock changes delivery rate.
      let count = this.speed === 'max' ? 128 : 1;
      while (this.state === 'playing' && this.pending.length && count-- > 0 && this.socket.bufferedAmount < 1024 * 1024) {
        const candle = this.pending.shift();
        if (['CALL','PUT'].includes(candle.ai_signal)) this.signals.push({
          timestamp:candle.timestamp, as_of:candle.as_of, close:candle.close, ai_signal:candle.ai_signal });
        this.position++;
        this.send('candle', { sequence: this.position, total: this.rows.length, candle });
      }
      if (this.position === this.rows.length) {
        this.state = 'complete'; this.pipeline.close(); this.pipeline = null; this.status();
      }
    } catch (error) { if (epoch === this.epoch) this.fail(error); }
    finally {
      if (epoch === this.epoch) { this.busy = false; this.schedule(speedDelay(this.speed)); }
    }
  }
}
module.exports = { ReplaySession, speedDelay };
