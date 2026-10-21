const repository = require('../services/candles.repository');
async function getHistoricalCandles(req, res) {
  try {
    const range = repository.parseRange(req.method === 'GET' ? req.query : req.body);
    const candles = await repository.loadRange(range);
    res.json({ success: true, candles, execution: 'Raw candles only. Use /ws/replay for pipeline simulation.' });
  } catch (error) { res.status(400).json({ success: false, error: error.message }); }
}
module.exports = { getHistoricalCandles };
