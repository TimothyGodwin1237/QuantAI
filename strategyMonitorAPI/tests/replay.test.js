const test = require('node:test');
test('historical feed excludes malformed and off-minute source bars without repairing values', () => {
  const { validMinuteCandle } = require('../src/services/candles.repository');
  const good = { timestamp: '2021-01-04T04:00:00Z', open: 100, high: 102, low: 99, close: 101, volume: 0 };
  assert.equal(validMinuteCandle(good), true);
  for (const changed of [{ volume: -1 }, { volume: null }, { low: 101 }, { close: Infinity }, { timestamp: '2021-01-04T04:00:30Z' }])
    assert.equal(validMinuteCandle({ ...good, ...changed }), false);
});
const assert = require('node:assert/strict');
const { ReplaySession, speedDelay } = require('../src/services/replay.session');
const { parseRange, calendarSummary } = require('../src/services/candles.repository');
const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
async function until(predicate) {
  for (let i = 0; i < 200 && !predicate(); i++) await wait(5);
  assert.ok(predicate(), 'Timed out waiting for session state');
}
function fixture(overrides = {}, count = 20) {
  const events = [], rows = Array.from({ length: count }, (_, i) => ({ timestamp: i }));
  const pipeline = { model: { run_id: 'test' }, init: async () => {},
    processClosedCandles: async candles => candles.map(c => ({ ...c, ai_signal: 'NO_TRADE' })), close() {} };
  const socket = { readyState: 1, bufferedAmount: 0, send: value => events.push(JSON.parse(value)) };
  const session = new ReplaySession(socket, { repository: { parseRange: () => ({}),
    loadRange: async () => rows, loadWarmup: async () => [] }, createPipeline: () => pipeline, ...overrides });
  return { session, events, socket, pipeline };
}
test('date ranges are inclusive IST days and reject invalid or excessive ranges', () => {
  assert.deepEqual(parseRange({ from_date: '2024-08-08', to_date: '2024-08-08' }),
    { from: '2024-08-07T18:30:00.000Z', until: '2024-08-08T18:30:00.000Z' });
  for (const dates of [['2024-02-30', '2024-03-01'], ['2024-08-08', '2024-08-07'], ['2020-01-01', '2025-01-01']])
    assert.throws(() => parseRange({ from_date: dates[0], to_date: dates[1] }));
  assert.doesNotThrow(() => parseRange({ from_date: '2024-01-01', to_date: '2024-12-31' }));
  assert.throws(() => parseRange({ from_date: '2024-01-01', to_date: '2025-01-01' }), /366 days/);
});
test('speed uses minute duration and validates the supported multipliers', () => {
  assert.equal(speedDelay(1), 60000); assert.equal(speedDelay(50), 1200); assert.equal(speedDelay('max'), 0);
  assert.throws(() => speedDelay(0)); assert.throws(() => speedDelay('5'));
});
test('pause freezes delivery; max resumes every candle in order; stop clears state', async () => {
  const { session, events } = fixture();
  await session.start({ speed: 50 });
  await until(() => events.some(e => e.type === 'candle'));
  session.command({ action: 'pause' });
  const before = session.position;
  await wait(30); assert.equal(session.position, before);
  session.command({ action: 'speed', speed: 'max' });
  await wait(10); assert.equal(session.position, before);
  session.command({ action: 'play' });
  await until(() => session.state === 'complete');
  assert.deepEqual(events.filter(e => e.type === 'candle').map(e => e.sequence), Array.from({ length: 20 }, (_, i) => i + 1));
  session.stop(); assert.equal(session.state, 'idle'); assert.equal(session.position, 0);
});
test('stop cancels an in-flight inference without publishing stale candles', async () => {
  const { session, pipeline, events } = fixture();
  let resolve;
  pipeline.processClosedCandles = () => new Promise(r => { resolve = r; });
  await session.start({ speed: 'max' });
  await until(() => Boolean(resolve)); session.stop(); resolve([{ ai_signal: 'CALL' }]);
  await wait(20); assert.equal(events.filter(e => e.type === 'candle').length, 0);
});
test('slow socket applies backpressure and resumes without losing data', async () => {
  const { session, socket, events } = fixture();
  socket.bufferedAmount = 2 * 1024 * 1024;
  await session.start({ speed: 'max' }); await wait(30);
  assert.equal(session.position, 0);
  socket.bufferedAmount = 0; await until(() => session.state === 'complete');
  assert.equal(events.filter(e => e.type === 'candle').length, 20);
});

test('calendar context resolves actual previous traded IST date including a holiday and Monday', () => {
  const seed = ['2024-08-14T03:45:00Z', '2024-08-14T10:00:00Z', '2024-08-16T03:45:00Z']
    .map(timestamp => ({ timestamp }));
  assert.equal(calendarSummary(seed.slice(0, 2), '2024-08-15T18:30:00Z').previous_trading_date, '2024-08-14');
  assert.deepEqual(calendarSummary(seed, '2024-08-18T18:30:00Z'), {
    timezone: 'Asia/Kolkata', warmup_sessions: 2, previous_trading_date: '2024-08-16', source: 'observed_database_sessions',
  });
  assert.equal(calendarSummary(seed, '2024-08-16T04:00:00Z').previous_trading_date, '2024-08-14');
});

test('paced playback only sends the next candle through inference and pause preserves its place', async () => {
  const { session, pipeline, events } = fixture();
  const batches = [];
  pipeline.processClosedCandles = async rows => { batches.push(rows); return rows.map(row => ({ ...row, ai_signal: 'CALL' })); };
  await session.start({ speed: 50 });
  await until(() => events.some(event => event.type === 'candle'));
  session.command({ action: 'pause' });
  assert.deepEqual(batches.map(batch => batch.length), [1]);
  session.command({ action: 'reset' });
});

test('max playback keeps all timestamps in sequence across processing batches', async () => {
  const { session, events, pipeline } = fixture({}, 2300);
  const batches = [];
  pipeline.processClosedCandles = async rows => { batches.push(rows.length); return rows; };
  await session.start({ speed: 'max' });
  await until(() => session.state === 'complete');
  assert.deepEqual(batches, [1024, 1024, 252]);
  assert.deepEqual(events.filter(e => e.type === 'candle').map(e => e.candle.timestamp), Array.from({ length: 2300 }, (_, i) => i));
});

test('switching max to paced preserves buffered output and does not infer extra candles', async () => {
  const { session, socket, pipeline, events } = fixture({}, 1100);
  const sizes = [];
  pipeline.processClosedCandles = async rows => { sizes.push(rows.length); return rows; };
  const send = socket.send;
  socket.send = value => {
    send(value);
    if (JSON.parse(value).type === 'candle' && session.position === 1) session.command({ action: 'pause' });
  };
  await session.start({ speed: 'max' });
  await until(() => session.state === 'paused');
  assert.equal(session.position, 1);
  assert.equal(session.pending.length, 1023);
  session.command({ action: 'speed', speed: 50 });
  session.command({ action: 'play' });
  await until(() => session.position === 2);
  session.command({ action: 'pause' });
  assert.deepEqual(sizes, [1024]);
  session.stop();
  assert.equal(session.pending.length, 0);
  assert.deepEqual(events.filter(e => e.type === 'candle').map(e => e.sequence), [1, 2]);
});

test('pause and resume during warmup cannot start inference before initialization', async () => {
  const { session, pipeline, events } = fixture();
  let finishInit, calls = 0;
  pipeline.init = () => new Promise(resolve => { finishInit = resolve; });
  pipeline.processClosedCandles = async rows => { calls++; return rows; };
  const starting = session.start({ speed: 'max' });
  await until(() => Boolean(finishInit));
  session.command({ action: 'pause' }); session.command({ action: 'play' });
  await wait(20); assert.equal(calls, 0);
  finishInit(); await starting;
  await until(() => session.state === 'complete');
  assert.equal(events.filter(e => e.type === 'ready').length, 1);
});

test('reset rotates replay identity and suppresses an older asynchronous warmup', async () => {
  const { session, pipeline, events } = fixture();
  let finishInit;
  pipeline.init = () => new Promise(resolve => { finishInit = resolve; });
  const starting = session.start({ speed: 'max' });
  await until(() => Boolean(finishInit));
  const previousId = session.id;
  session.command({ action: 'reset' });
  assert.notEqual(session.id, previousId);
  assert.equal(events.at(-2).type, 'reset');
  assert.equal(events.at(-1).state, 'idle');
  finishInit(); await starting;
  assert.equal(events.filter(e => e.type === 'ready' || e.type === 'candle').length, 0);
});

test('invalid commands and partial inference responses are rejected', async () => {
  const { session, pipeline, events } = fixture();
  assert.throws(() => session.command(null), /command object/);
  pipeline.processClosedCandles = async () => [];
  await session.start({ speed: 'max' }); await until(() => session.state === 'error');
  assert.match(events.find(e => e.type === 'error').message, /every replay candle/);
});
