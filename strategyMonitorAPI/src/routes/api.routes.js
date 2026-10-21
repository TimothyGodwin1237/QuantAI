const express = require('express');
const router = express.Router();

const { getHistoricalCandles } = require('../controllers/candles.controller');
const { getHealth, getDateBounds } = require('../controllers/status.controller');

// System status & metadata
router.get('/health', getHealth);
router.get('/date-bounds', getDateBounds);

// Candles & Backtest run endpoints (supports both GET query and POST JSON body)
router.get('/historical-candles', getHistoricalCandles);
router.post('/historical-candles', getHistoricalCandles);

router.get('/backtest-run', getHistoricalCandles);
router.post('/backtest-run', getHistoricalCandles);

module.exports = router;
