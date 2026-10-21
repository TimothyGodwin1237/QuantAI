const db = require('../config/db');
function parseRange(input) {
  const valid = value => typeof value === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(value)
    && !Number.isNaN(Date.parse(value)) && new Date(value).toISOString().slice(0, 10) === value;
  if (!valid(input.from_date) || !valid(input.to_date)) throw new Error('Select valid from_date and to_date');
  const from = new Date(`${input.from_date}T00:00:00+05:30`);
  const until = new Date(new Date(`${input.to_date}T00:00:00+05:30`).getTime() + 86400000);
  if (until <= from || until - from > 93 * 86400000) throw new Error('Select an ordered range of at most 93 days');
  if (input.symbol && input.symbol !== 'NIFTY') throw new Error('Only NIFTY is supported');
  return { from: from.toISOString(), until: until.toISOString() };
}
const columns = 'timestamp, open, high, low, close, volume, symbol, interval, is_muhurat';
function normalize(row) {
  const output = { ...row, timestamp: new Date(row.timestamp).toISOString() };
  for (const key of ['open', 'high', 'low', 'close', 'volume']) output[key] = Number(row[key] || 0);
  return output;
}
async function loadRange(range) {
  const result = await db.query(`SELECT DISTINCT ON (timestamp) ${columns} FROM raw_underlying_candles
    WHERE symbol = 'NIFTY' AND interval = 'ONE_MINUTE' AND timestamp >= $1 AND timestamp < $2
    ORDER BY timestamp, id`, [range.from, range.until]);
  if (!result.rows.length) throw new Error('No NIFTY candles exist in the selected dates');
  return result.rows.map(normalize);
}
async function loadWarmup(before) {
  // Same fixed bootstrap for live and replay. Complete prior days anchor PDH/PDL/PDC.
  const result = await db.query(`SELECT DISTINCT ON (timestamp) ${columns} FROM raw_underlying_candles
    WHERE symbol = 'NIFTY' AND interval = 'ONE_MINUTE' AND timestamp >= (date_trunc('day', $1::timestamptz AT TIME ZONE 'Asia/Kolkata') AT TIME ZONE 'Asia/Kolkata') - interval '20 days'
      AND timestamp < $1 ORDER BY timestamp, id`, [before]);
  return result.rows.map(normalize);
}
module.exports = { parseRange, loadRange, loadWarmup };
