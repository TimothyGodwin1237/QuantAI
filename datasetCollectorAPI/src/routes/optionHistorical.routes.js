const express = require('express');
const router = express.Router();
const {
  fetchOptionCandles,
  collectOptionCandles,
  getStoredOptionCandles,
  deleteOptionCandles
} = require('../controllers/optionHistorical.controller');

router.get('/fetch', fetchOptionCandles);
router.post('/fetch', fetchOptionCandles);

router.post('/collect', collectOptionCandles);

router.get('/stored', getStoredOptionCandles);
router.get('/candles', getStoredOptionCandles);

router.delete('/candles', deleteOptionCandles);

module.exports = router;
