const db = require('../config/db');
const WARMUP_SESSIONS = 20;
function parseRange(input) {
  const valid = value => typeof value === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(value)
    && !Number.isNaN(Date.parse(value)) && new Date(value).toISOString().slice(0, 10) === value;
  if (!valid(input.from_date) || !valid(input.to_date)) throw new Error('Select valid from_date and to_date');
  const from = new Date(`${input.from_date}T00:00:00+05:30`);
  const until = new Date(new Date(`${input.to_date}T00:00:00+05:30`).getTime() + 86400000);
  if (until <= from || until - from > 366 * 86400000) throw new Error('Select an ordered range of at most 366 days');
  if (input.symbol && input.symbol !== 'NIFTY') throw new Error('Only NIFTY is supported');
  return { from: from.toISOString(), until: until.toISOString() };
}
const columns = 'timestamp, open, high, low, close, volume, symbol, interval, is_muhurat';
function normalize(row) {
  const output = { ...row, timestamp: new Date(row.timestamp).toISOString() };
  for (const key of ['open', 'high', 'low', 'close']) output[key] = Number(row[key]);
  output.volume = Number(row.volume ?? 0);
  return output;
}
function validMinuteCandle(row) {
  const time = new Date(row.timestamp).getTime();
  const values = ['open', 'high', 'low', 'close', 'volume'].map(key => row[key] == null ? NaN : Number(row[key]));
  const [open, high, low, close, volume] = values;
  return Number.isFinite(time) && time % 60000 === 0 && values.every(Number.isFinite)
    && Math.min(open, high, low, close) > 0 && volume >= 0
    && high >= Math.max(open, close) && low <= Math.min(open, close);
}
async function loadRange(range) {
  const result = await db.query(`SELECT DISTINCT ON (timestamp) ${columns} FROM raw_underlying_candles
    WHERE symbol = 'NIFTY' AND interval = 'ONE_MINUTE' AND timestamp >= $1 AND timestamp < $2
    ORDER BY timestamp, id`, [range.from, range.until]);
  const valid = result.rows.filter(validMinuteCandle);
  if (!valid.length) throw new Error('No valid minute-aligned NIFTY candles exist in the selected dates');
  return valid.map(normalize);
}
async function loadWarmup(before, sessions = WARMUP_SESSIONS) {
  if (!Number.isFinite(Date.parse(before))) throw new Error('Invalid warmup timestamp');
  if (!Number.isInteger(sessions) || sessions < 1 || sessions > 252) throw new Error('Invalid warmup session count');
  // Discover dates with actual eligible observations, without a calendar-day cutoff.
  // A Monday, holiday, long closure, or special weekend session follows the same
  // data-backed calendar. Include the current partial session for a live restart.
  const result = await db.query(`WITH previous_sessions AS (
      SELECT (timestamp AT TIME ZONE 'Asia/Kolkata')::date AS session_date
      FROM raw_underlying_candles
      WHERE symbol = 'NIFTY' AND interval = 'ONE_MINUTE'
        AND timestamp < (date_trunc('day', $1::timestamptz AT TIME ZONE 'Asia/Kolkata') AT TIME ZONE 'Asia/Kolkata')
        AND (timestamp AT TIME ZONE 'Asia/Kolkata')::time BETWEEN time '09:15' AND time '15:30'
        AND COALESCE(is_muhurat, false) = false
        AND open > 0 AND low > 0 AND high >= open AND high >= close AND low <= open AND low <= close
      GROUP BY session_date ORDER BY session_date DESC LIMIT $2
    ), bootstrap AS (
      SELECT COALESCE(MIN(session_date), ($1::timestamptz AT TIME ZONE 'Asia/Kolkata')::date)
        ::timestamp AT TIME ZONE 'Asia/Kolkata' AS earliest FROM previous_sessions
    )
    SELECT DISTINCT ON (timestamp) ${columns} FROM raw_underlying_candles
    WHERE symbol = 'NIFTY' AND interval = 'ONE_MINUTE'
      AND timestamp >= (SELECT earliest FROM bootstrap) AND timestamp < $1
      AND (timestamp AT TIME ZONE 'Asia/Kolkata')::time BETWEEN time '09:15' AND time '15:30'
      AND COALESCE(is_muhurat, false) = false
      AND open > 0 AND low > 0 AND high >= open AND high >= close AND low <= open AND low <= close
    ORDER BY timestamp, id`, [before, sessions]);
  return result.rows.filter(validMinuteCandle).map(normalize);
}
function calendarSummary(seed, before) {
  const localDate = timestamp => new Date(new Date(timestamp).getTime() + 330 * 60000).toISOString().slice(0, 10);
  const target = localDate(before);
  const dates = [...new Set(seed.map(row => localDate(row.timestamp)))].filter(day => day < target).sort();
  return { timezone: 'Asia/Kolkata', warmup_sessions: dates.length,
    previous_trading_date: dates.at(-1) || null, source: 'observed_database_sessions' };
}
module.exports = { parseRange, loadRange, loadWarmup, calendarSummary, validMinuteCandle, WARMUP_SESSIONS };
