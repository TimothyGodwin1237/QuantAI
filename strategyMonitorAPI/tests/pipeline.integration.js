const assert = require('node:assert/strict');
const { once } = require('node:events');
const { WebSocket } = require('ws');
const { createServer } = require('../src/server');
const db = require('../src/config/db');
const { CandlePipeline } = require('../src/services/candle-pipeline');
const { parseRange, loadRange, loadWarmup } = require('../src/services/candles.repository');

async function main() {
  const range = parseRange({ from_date: '2024-08-08', to_date: '2024-08-08' });
  const [rows, seed] = await Promise.all([loadRange(range), loadWarmup(range.from)]);
  const batch = new CandlePipeline(), live = new CandlePipeline(), changed = new CandlePipeline();
  let expected;
  try {
    await Promise.all([batch.init(seed), live.init(seed), changed.init(seed)]);
    expected = await batch.processClosedCandles(rows);
    const cut = rows.length - 5;
    const streamed = await live.processClosedCandles(rows.slice(0, cut));
    for (const row of rows.slice(cut)) streamed.push(...await live.processClosedCandles([row]));
    assert.deepEqual(streamed, expected, 'Single closed-candle processing diverged from batch replay');
    const altered = rows.map((row, i) => i < cut ? row : { ...row,
      open: row.open * 1.1, high: row.high * 1.1, low: row.low * 1.1, close: row.close * 1.1 });
    const perturbed = await changed.processClosedCandles(altered);
    assert.deepEqual(perturbed.slice(0, cut), expected.slice(0, cut), 'Future prices changed an earlier signal');
    assert.ok(expected.some(row => row.move_score !== null), 'No model inference occurred');
    for (const row of expected) {
      const trace = row.pipeline_trace;
      assert.equal(trace.input_timestamp, row.timestamp);
      assert.equal(trace.final_signal, row.ai_signal);
      if (row.move_score !== null) {
        assert.deepEqual(trace.stage1.output, [row.move_score]);
        assert.deepEqual(trace.stage2.output, [row.call_score]);
        assert.equal(trace.policy.classes[trace.policy.output[0]], row.ai_signal);
        assert.deepEqual(trace.feature_generation.non_finite_features, []);
      } else {
        assert.equal(trace.stage1.status, 'skipped');
        assert.equal(trace.policy.output, null);
      }
    }
    await assert.rejects(live.processClosedCandles([rows.at(-1)]), /strictly increasing/);
    console.log(`PASS: ${rows.length} DB candles; batch/live equivalence, future perturbation, duplicate rejection`);
  } finally { batch.close(); live.close(); changed.close(); }
  const server = createServer(); server.listen(0, '127.0.0.1'); await once(server, 'listening');
  const ws = new WebSocket(`ws://127.0.0.1:${server.address().port}/ws/replay`);
  try {
    const streamed = [];
    const completed = new Promise((resolve, reject) => {
      const timer = setTimeout(() => reject(new Error('Replay integration timed out')), 120000);
      ws.on('message', data => {
        const event = JSON.parse(data);
        if (event.type === 'error') { clearTimeout(timer); reject(new Error(event.message)); }
        if (event.type === 'candle') streamed.push(event.candle);
        if (event.type === 'status' && event.state === 'complete') { clearTimeout(timer); resolve(); }
      });
      ws.on('error', error => { clearTimeout(timer); reject(error); });
    });
    await once(ws, 'open');
    ws.send(JSON.stringify({ action: 'play', from_date: '2024-08-08', to_date: '2024-08-08', speed: 'max' }));
    await completed;
    assert.deepEqual(streamed, expected, 'WebSocket playback differed from the shared inference processor');
    console.log('PASS: actual WebSocket database replay and ordered model signals');
    process.env.LIVE_INGEST_TOKEN = 'integration-test-token';
    const endpoint = `http://127.0.0.1:${server.address().port}/api/live/candles`;
    const unauthorized = await fetch(endpoint, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ candles: rows }) });
    assert.equal(unauthorized.status, 401);
    const liveSocket = new WebSocket(`ws://127.0.0.1:${server.address().port}/ws/live`);
    try {
      const liveRows = [];
      const received = new Promise((resolve, reject) => {
        const timer = setTimeout(() => reject(new Error('Live stream timed out')), 60000);
        liveSocket.on('message', data => {
          const event = JSON.parse(data);
          if (event.type === 'candle') liveRows.push(event.candle);
          if (liveRows.length === rows.length) { clearTimeout(timer); resolve(); }
        });
      });
      await once(liveSocket, 'open');
      const response = await fetch(endpoint, { method: 'POST', headers: { 'Content-Type': 'application/json', Authorization: 'Bearer integration-test-token' }, body: JSON.stringify({ candles: rows }) });
      assert.equal(response.status, 200);
      assert.deepEqual((await response.json()).candles, expected);
      await received;
      assert.deepEqual(liveRows, expected);
      console.log('PASS: authenticated live ingestion and live WebSocket match offline replay');
    } finally { liveSocket.terminate(); }
  } finally { ws.terminate(); server.shutdown(); await db.pool.end(); }
}
main().catch(error => { console.error(error); process.exitCode = 1; db.pool.end(); });
