const { loadOptionCandles } = require('../services/options.repository');

async function getOptionCandles(req, res) {
  try {
    const { symbol, option_type, strike, timestamp, expiry_date } = req.query;
    if (!strike) {
      return res.status(400).json({ error: 'Parameter strike is required' });
    }
    if (!timestamp) {
      return res.status(400).json({ error: 'Parameter timestamp is required' });
    }

    const data = await loadOptionCandles({
      symbol: symbol || 'NIFTY',
      option_type: option_type || 'CALL',
      strike: Number(strike),
      timestamp,
      expiry_date
    });

    res.json({
      success: true,
      ...data
    });
  } catch (error) {
    console.error('[getOptionCandles Error]', error.message);
    res.status(400).json({
      success: false,
      error: error.message
    });
  }
}

module.exports = { getOptionCandles };

