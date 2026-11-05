// Database replay uses the production predictor; CSVs are evidence only.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { once } = require('node:events');
const { WebSocket } = require('ws');
const { createServer } = require('../src/server');
const { CandlePipeline } = require('../src/services/candle-pipeline');
const { listModels } = require('../src/services/signals.service');
const { ReplaySession } = require('../src/services/replay.session');
const repo = require('../src/services/candles.repository');
const db = require('../src/config/db');

async function main() {
  const model = listModels().find(m => m.architecture === 'raw_event_v2'
    && (!process.env.DEVELOPMENT_RUN_ID || m.id === process.env.DEVELOPMENT_RUN_ID));
  assert.ok(model, 'Verified frozen development model required');
  assert.equal(model.deployment_eligible, false);
  assert.deepEqual(model.supported_replay, { from_date: '2020-01-01', to_date: '2026-12-31' });
  const day = process.env.DEVELOPMENT_REPLAY_DAY || '2026-01-02'; // Branch coverage only; never model/policy selection.
  const evidence = day < '2026-01-01' ? 'selection_predictions.csv' : 'evaluation_2026/inference_predictions.csv';
  const lines = fs.readFileSync(path.join(model.directory, evidence), 'utf8').trim().split(/\r?\n/);
  const columns = Object.fromEntries(lines.shift().split(',').map((name, i) => [name, i]));
  const expected = new Map(lines.map(line => line.split(',')).filter(row => row[columns.timestamp].startsWith(day)).map(row => [
    new Date(row[columns.timestamp].replace(' ', 'T')).getTime(), {
      signal: ['CALL', 'PUT', 'NO_TRADE'][Number(row[columns.actionable_event])],
      move: Number(row[columns.move_score]), call: Number(row[columns.call_score]), native: row[columns.native_candidate] === 'True',
    }]));
  const compare = rows => {
    let candidates = 0, signals = 0, maxError = 0;
    for (const row of rows) {
      const saved = expected.get(new Date(row.timestamp).getTime());
      if (!saved) { assert.equal(row.ai_signal, 'NO_TRADE'); continue; }
      assert.equal(row.ai_signal, saved.signal, row.timestamp);
      if (saved.native) {
        assert.notEqual(row.move_score, null);
        maxError = Math.max(maxError, Math.abs(row.move_score - saved.move), Math.abs(row.call_score - saved.call));
        assert.ok(maxError < 1e-7, `Score mismatch at ${row.timestamp}: ${maxError}`);
        candidates++;
      } else assert.equal(row.move_score, null);
      signals += row.ai_signal !== 'NO_TRADE';
    }
    assert.ok(candidates > 0);
    return { candles: rows.length, candidates, signals, maxError };
  };
  const rejected = new ReplaySession({ readyState: 1, send() {} }, { repository: {
    parseRange: repo.parseRange, loadRange() { throw new Error('Invalid range queried'); },
  } });
  await assert.rejects(rejected.start({ model_id: model.id, from_date: '2019-12-31', to_date: '2019-12-31' }), /supports only/);
  const range = repo.parseRange({ from_date: day, to_date: day });
  const [rows, seed] = await Promise.all([repo.loadRange(range), repo.loadWarmup(range.from)]);
  const batch = new CandlePipeline(model.id), prefix = new CandlePipeline(model.id);
  let stats;
  try {
    await batch.init(seed); const all = await batch.processClosedCandles(rows); stats = compare(all);
    await prefix.init(seed);
    const split = 90;
    assert.deepEqual(await prefix.processClosedCandles(rows.slice(0, 1)), all.slice(0, 1), 'First paced candle may have no eligible candidates');
    assert.deepEqual(await prefix.processClosedCandles(rows.slice(1, split)), all.slice(1, split));
    for (let i = split; i < split + 5; i++) {
      assert.deepEqual((await prefix.processClosedCandles([rows[i]]))[0], all[i], 'One-candle/prefix equivalence');
    }
  } finally { batch.close(); prefix.close(); }
  const server = createServer(); server.listen(0, '127.0.0.1'); await once(server, 'listening');
  const ws = new WebSocket(`ws://127.0.0.1:${server.address().port}/ws/replay`); const received = [];
  try {
    const completion = new Promise((resolve, reject) => {
      const timer = setTimeout(() => reject(new Error('WebSocket replay timeout')), 120000);
      ws.on('message', data => {
        try {
          const message = JSON.parse(data);
          if (message.type === 'error') throw new Error(message.message);
          if (message.type === 'candle') { assert.equal(message.sequence, received.length + 1); received.push(message.candle); }
          if (message.type === 'status' && message.state === 'complete') { clearTimeout(timer); resolve(); }
        } catch (e) { clearTimeout(timer); reject(e); }
      });
      ws.on('error', error => { clearTimeout(timer); reject(error); });
    });
    await once(ws, 'open');
    const replayStarted = Date.now();
    ws.send(JSON.stringify({ action: 'play', model_id: model.id, from_date: day, to_date: day, speed: 'max' }));
    await completion;
    assert.equal(received.length, rows.length);
    const receipt = { verification_passed: true, day, model_id: model.id, batch: stats, websocket: compare(received),
      prefix_and_single_candle_parity: true, invalid_development_replay_dates_rejected: true,
      websocket_elapsed_seconds: (Date.now() - replayStarted) / 1000 };
    const receiptPath = process.env.DEVELOPMENT_RECEIPT_PATH || path.join(model.directory, `runtime_verification_${day}.json`);
    fs.writeFileSync(receiptPath, JSON.stringify(receipt, null, 2), { flag: process.env.DEVELOPMENT_RECEIPT_PATH ? 'wx' : 'w' });
    console.log(JSON.stringify(receipt));
  } finally { ws.terminate(); server.shutdown(); }
}
main().catch(error => { console.error(error); process.exitCode = 1; }).finally(() => db.pool.end());
