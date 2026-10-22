const { spawn } = require('node:child_process');
const readline = require('node:readline');
const path = require('node:path');
const { engineRoot, resolveModel } = require('./signals.service');

class CandlePipeline {
  constructor(modelId, options = {}) {
    this.model = resolveModel(modelId, options);
    this.pending = new Map();
    this.counter = 0;
    this.closed = false;
    const python = process.env.QUANT_PYTHON || path.join(engineRoot, '.venv', 'Scripts', 'python.exe');
    this.child = spawn(python, ['-B', '-u', path.resolve(__dirname, '../runtime/candle_pipeline.py')],
      { cwd: engineRoot, windowsHide: true, stdio: ['pipe', 'pipe', 'pipe'] });
    readline.createInterface({ input: this.child.stdout }).on('line', line => {
      try {
        const reply = JSON.parse(line), pending = this.pending.get(reply.id);
        if (!pending) return;
        clearTimeout(pending.timer); this.pending.delete(reply.id);
        reply.error ? pending.reject(new Error(reply.error)) : pending.resolve(reply.result);
      } catch { this.close(new Error('Invalid inference worker response')); }
    });
    this.child.stderr.on('data', data => console.error('[Inference]', data.toString().trim()));
    this.child.on('error', error => this.close(error));
    this.child.on('exit', () => this.close(new Error('Inference worker exited')));
    this.child.stdin.on('error', error => this.close(error));
  }
  request(method, payload) {
    if (this.closed) return Promise.reject(new Error('Inference session is closed'));
    const id = ++this.counter;
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => this.close(new Error('Inference timed out')), 120000);
      this.pending.set(id, { resolve, reject, timer });
      this.child.stdin.write(JSON.stringify({ id, method, ...payload }) + '\n');
    });
  }
  init(seed) { return this.request('init', { directory: this.model.directory, seed }); }
  processClosedCandles(candles) { return this.request('process', { candles }); }
  close(error = new Error('Inference cancelled')) {
    if (this.closed) return;
    this.closed = true;
    for (const p of this.pending.values()) { clearTimeout(p.timer); p.reject(error); }
    this.pending.clear(); this.child.kill();
  }
}
module.exports = { CandlePipeline };
