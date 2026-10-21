const db = require('../config/db');
const { resolveModel } = require('../services/signals.service');
async function getHealth(req, res) {
  const database = await db.testConnection();
  let aiModel;
  try { aiModel = { available: true, ...resolveModel() }; }
  catch (error) { aiModel = { available: false, error: error.message }; }
  res.json({ status: 'online', service: 'strategy-monitor-api', database, aiModel });
}
async function getDateBounds(req, res) {
  try {
    const { rows } = await db.query(`SELECT MIN(timestamp) AS earliest, MAX(timestamp) AS latest,
      COUNT(*)::int AS total FROM raw_underlying_candles WHERE symbol='NIFTY' AND interval='ONE_MINUTE'`);
    res.json({ success: true, dateRange: { earliest: rows[0].earliest, latest: rows[0].latest,
      totalCandles: rows[0].total }, presets: [] });
  } catch (error) { res.status(503).json({ error: error.message }); }
}
module.exports = { getHealth, getDateBounds };
