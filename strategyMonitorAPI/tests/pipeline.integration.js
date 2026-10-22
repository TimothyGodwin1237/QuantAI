const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { once } = require('node:events');
const { WebSocket } = require('ws');
const { createServer } = require('../src/server');
const db = require('../src/config/db');
const { CandlePipeline } = require('../src/services/candle-pipeline');
const { resolveModel } = require('../src/services/signals.service');
const { parseRange, loadRange, loadWarmup, calendarSummary, WARMUP_SESSIONS } = require('../src/services/candles.repository');

async function verifyTrainingScoreParity(day = '2026-05-04') {
  // Prediction artifacts are used only as independent test evidence, never by
  // runtime inference or replay. Training scored these with full history.
  const pipeline = new CandlePipeline();
  try {
    const lines = fs.readFileSync(path.join(pipeline.model.directory, 'test_predictions.csv'), 'utf8').trim().split(/\r?\n/);
    const header = lines.shift().split(',');
    const columns = Object.fromEntries(header.map((name, i) => [name, i]));
    for (const name of ['timestamp', 'move_score', 'call_score']) assert.ok(name in columns, `Missing test column ${name}`);
    const expected = new Map(lines.map(line => line.split(',')).filter(row => row[columns.timestamp].startsWith(day))
      .map(row => [new Date(row[columns.timestamp].replace(' ', 'T')).getTime(), {
        move: Number(row[columns.move_score]), call: Number(row[columns.call_score]),
      }]));
    assert.ok(expected.size > 100, `Training test evidence must contain at least 100 predictions on ${day}`);
    const range = parseRange({ from_date: day, to_date: day });
    const [rows, seed] = await Promise.all([loadRange(range), loadWarmup(range.from)]);
    await pipeline.init(seed);
    const replay = await pipeline.processClosedCandles(rows);
    let compared = 0, largestDifference = 0;
    for (const row of replay) {
      const saved = expected.get(new Date(row.timestamp).getTime());
      if (!saved) continue;
      assert.notEqual(row.move_score, null, `Missing replay model inputs at training-eligible ${row.timestamp}`);
      const difference = Math.max(Math.abs(saved.move - row.move_score), Math.abs(saved.call - row.call_score));
      largestDifference = Math.max(largestDifference, difference);
      assert.ok(difference <= 1e-7, `Training/replay scores diverged at ${row.timestamp}: ${difference}`);
      compared++;
    }
    assert.equal(compared, expected.size, 'Every saved eligible timestamp must be reproduced by database replay');
    console.log(`PASS: ${day} full-history training/replay score parity for ${compared} rows; maximum error ${largestDifference}`);
  } finally { pipeline.close(); }
}

async function verifyCalendarReplay(day, expectedPrevious) {
  const range = parseRange({ from_date: day, to_date: day });
  const [rows, seed] = await Promise.all([loadRange(range), loadWarmup(range.from)]);
  const calendar = calendarSummary(seed, range.from);
  assert.equal(calendar.previous_trading_date, expectedPrevious);
  assert.equal(calendar.warmup_sessions, WARMUP_SESSIONS);
  const pipeline = new CandlePipeline();
  try {
    await pipeline.init(seed);
    const results = await pipeline.processClosedCandles(rows);
    const ready = results.filter(row => row.move_score !== null);
    assert.ok(ready.length > 100, `Expected eligible model inputs after the closure on ${day}`);
    const previousDay = seed.filter(row => new Date(new Date(row.timestamp).getTime() + 330 * 60000)
      .toISOString().slice(0, 10) === expectedPrevious);
    const previous = { pdh_atr: Math.max(...previousDay.map(row => row.high)),
      pdl_atr: Math.min(...previousDay.map(row => row.low)), pdc_atr: previousDay.at(-1).close };
    for (const row of ready) {
      const features = row.pipeline_trace.feature_generation.model_input_features;
      assert.ok(Object.values(features).every(Number.isFinite));
      for (const [name, level] of Object.entries(previous)) {
        const expected = (row.close - level) / (features.atr_pct * row.close);
        assert.ok(Math.abs(features[name] - expected) < 1e-8, `${name} did not use ${expectedPrevious}`);
      }
    }
    console.log(`PASS: ${day} uses actual prior session ${expectedPrevious}; ${ready.length} finite feature rows and correct PDH/PDL/PDC`);
  } finally { pipeline.close(); }
}

async function verifyMonthReplay(month = '2026-07') {
  assert.match(month, /^\d{4}-\d{2}$/, 'Replay audit month must use YYYY-MM');
  const [year, number] = month.split('-').map(Number);
  const lastDay = new Date(Date.UTC(year, number, 0)).getUTCDate();
  const range = parseRange({ from_date: `${month}-01`, to_date: `${month}-${lastDay}` });
  const model = resolveModel();
  const lines = fs.readFileSync(path.join(model.directory, 'test_replay_predictions.csv'), 'utf8').trim().split(/\r?\n/);
  const columns = Object.fromEntries(lines.shift().split(',').map((name, i) => [name, i]));
  for (const name of ['timestamp', 'local_timestamp', 'move_score', 'call_score', 'prediction', 'reason', 'label']) {
    assert.ok(name in columns, `Missing replay audit column ${name}`);
  }
  const expected = new Map(lines.map(line => line.split(',')).filter(row => row[columns.local_timestamp].startsWith(month))
    .map(row => [new Date(row[columns.timestamp].replace(' ', 'T')).getTime(), {
      move: Number(row[columns.move_score]), call: Number(row[columns.call_score]),
      prediction: ['CALL', 'PUT', 'NO_TRADE'][Number(row[columns.prediction])],
      reason: row[columns.reason], label: Number(row[columns.label]),
    }]));
  assert.ok(expected.size > 1000, `Frozen audit has insufficient month evidence for ${month}`);
  const monthly = JSON.parse(fs.readFileSync(path.join(model.directory, 'replay_metrics.json'), 'utf8')).monthly[month];
  assert.ok(monthly, `Missing frozen monthly report for ${month}`);
  const rows = await loadRange(range);
  const server = createServer(); server.listen(0, '127.0.0.1'); await once(server, 'listening');
  const ws = new WebSocket(`ws://127.0.0.1:${server.address().port}/ws/replay`);
  let received = 0, compared = 0, unknownOutcomes = 0, unknownOutcomeSignals = 0, largestDifference = 0;
  const counts = { CALL: 0, PUT: 0 };
  try {
    const completed = new Promise((resolve, reject) => {
      const timer = setTimeout(() => reject(new Error('Month replay integration timed out')), 300000);
      const fail = error => { clearTimeout(timer); reject(error); };
      ws.on('error', fail);
      ws.on('message', data => {
        try {
          const event = JSON.parse(data);
          if (event.type === 'error') throw new Error(event.message);
          if (event.type === 'candle') {
            const row = event.candle, actualTimestamp = new Date(row.timestamp).getTime();
            assert.equal(event.sequence, received + 1, 'Month stream skipped or duplicated a sequence');
            assert.ok(received < rows.length, 'Month replay emitted an extra candle');
            assert.equal(actualTimestamp, new Date(rows[received].timestamp).getTime(), 'Month candles lost chronological order');
            assert.equal(row.model_name, model.run_id, 'Month replay changed the frozen model');
            received++;
            const saved = expected.get(actualTimestamp);
            if (saved) {
              assert.notEqual(row.move_score, null, `Missing finite-input replay row at ${row.timestamp}`);
              const difference = Math.max(Math.abs(saved.move - row.move_score), Math.abs(saved.call - row.call_score));
              largestDifference = Math.max(largestDifference, difference);
              assert.ok(difference <= 1e-7, `Full-history/month-replay score drift at ${row.timestamp}: ${difference}`);
              assert.equal(row.ai_signal, saved.prediction, `Policy state drift at ${row.timestamp}`);
              assert.equal(row.reason, saved.reason, `Policy reason drift at ${row.timestamp}`);
              assert.ok(Object.values(row.pipeline_trace.feature_generation.model_input_features).every(Number.isFinite));
              compared++;
              if (saved.label < 0) {
                unknownOutcomes++;
                unknownOutcomeSignals += row.ai_signal !== 'NO_TRADE';
              }
            } else {
              assert.equal(row.move_score, null, `Runtime inferred a row absent from the full-history audit: ${row.timestamp}`);
              assert.equal(row.ai_signal, 'NO_TRADE');
            }
            if (row.ai_signal !== 'NO_TRADE') counts[row.ai_signal]++;
          }
          if (event.type === 'status' && event.state === 'complete') {
            clearTimeout(timer); resolve();
          }
        } catch (error) { fail(error); }
      });
    });
    await once(ws, 'open');
    ws.send(JSON.stringify({ action: 'play', from_date: `${month}-01`, to_date: `${month}-${lastDay}`,
      model_id: path.basename(model.directory), speed: 'max' }));
    await completed;
    assert.equal(received, rows.length, 'Every database candle must reach the WebSocket');
    assert.equal(compared, expected.size, 'Every finite-input audit row must reach the WebSocket');
    assert.ok(unknownOutcomes > 0, 'Month test must exercise candles without complete future outcome labels');
    assert.equal(counts.CALL, monthly.call_signals);
    assert.equal(counts.PUT, monthly.put_signals);
    assert.equal(unknownOutcomeSignals, monthly.signals_without_complete_outcome);
    console.log(`PASS: ${month} actual WebSocket replay: ${received} candles, ${compared} scores, ${counts.CALL} CALL / ${counts.PUT} PUT; maximum score error ${largestDifference}; ${unknownOutcomes} unlabeled tails still processed`);
  } finally { ws.terminate(); server.shutdown(); }
}

async function main() {
  await verifyTrainingScoreParity();
  await verifyCalendarReplay('2024-08-16', '2024-08-14');
  await verifyCalendarReplay('2024-08-19', '2024-08-16');
  // Opt in because a full month exercises thousands of real database candles
  // and the production WebSocket batching, independently of outcome eligibility.
  if (process.env.REPLAY_INTEGRATION_MONTH) await verifyMonthReplay(process.env.REPLAY_INTEGRATION_MONTH);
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
    if (!batch.model.deployment_eligible) {
      const rejected = await fetch(endpoint, { method: 'POST', headers: { 'Content-Type': 'application/json', Authorization: 'Bearer integration-test-token' }, body: JSON.stringify({ candles: rows }) });
      assert.equal(rejected.status, 400);
      assert.match((await rejected.json()).error, /approved|80%/);
      console.log('PASS: diagnostic rejected model is usable offline and cannot enter live inference');
      return;
    }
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
if (require.main === module) main().catch(error => { console.error(error); process.exitCode = 1; db.pool.end(); });
module.exports = { verifyTrainingScoreParity, verifyMonthReplay };
