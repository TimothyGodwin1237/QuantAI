const express = require('express');
const router = express.Router();
const {
  fetchDhanCandles,
  fetchSmartAPICandles,
  collectAndSaveCandles,
  getStoredCandles,
  getRecordCount,
  getDatabaseTables,
  deleteCandles,
  deleteBatchRecords,
  deleteInstrument,
  deleteAllCandles
} = require('../controllers/historical.controller');

// Fetch historical candles directly from DhanHQ API
router.get('/dhan', fetchDhanCandles);
router.post('/dhan', fetchDhanCandles);
router.get('/smartapi', fetchSmartAPICandles);
router.post('/smartapi', fetchSmartAPICandles);

// Fetch from DhanHQ API and bulk save into PostgreSQL database
router.post('/collect', collectAndSaveCandles);
router.post('/fetch', collectAndSaveCandles);

// Read stored candles from database
router.get('/stored', getStoredCandles);
router.get('/candles', getStoredCandles);

// Tables & record stats endpoints
router.get('/tables', getDatabaseTables);
router.post('/count', getRecordCount);

// Delete candles endpoints
router.delete('/candles', deleteCandles);
router.post('/batch-delete', deleteBatchRecords);
router.delete('/batch-delete', deleteBatchRecords);
router.delete('/instrument/:symbol', deleteInstrument);
router.delete('/instrument', deleteInstrument);
router.delete('/all', deleteAllCandles);

module.exports = router;
