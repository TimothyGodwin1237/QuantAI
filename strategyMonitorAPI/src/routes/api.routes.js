const express = require('express');
const { timingSafeEqual } = require('node:crypto');
const { getHistoricalCandles } = require('../controllers/candles.controller');
const { getOptionCandles } = require('../controllers/options.controller');
const { getHealth, getDateBounds } = require('../controllers/status.controller');
const live = require('../services/live.service');
const router = express.Router();
router.get('/models', (req, res) => {
  try { res.json({ models: require('../services/signals.service').listModels() }); }
  catch (error) { res.status(500).json({ error: error.message }); }
});
router.get('/health', getHealth);
router.get('/date-bounds', getDateBounds);
router.get('/historical-candles', getHistoricalCandles);
router.get('/option-candles', getOptionCandles);
router.post('/premium-trade', async (req,res) => {
  try {
    const {signal,settings}=req.body;
    if (!signal || !['CALL','PUT'].includes(signal.ai_signal) || !Number.isFinite(Date.parse(signal.timestamp))
      || !Number.isFinite(Number(signal.close)) || Number(signal.close)<=0) throw new Error('Valid directional signal required');
    const timestamp=new Date(signal.timestamp).toISOString();
    const date=new Date(Date.parse(timestamp)+330*60000).toISOString().slice(0,10);
    const result=await require('../services/premium-simulation').simulate([{timestamp,close:Number(signal.close),ai_signal:signal.ai_signal,
      as_of:new Date(Date.parse(timestamp)+60000).toISOString()}],{from_date:date,to_date:date},{settings});
    res.json(result);
  } catch(error) { res.status(400).json({error:error.message}); }
});
router.post('/historical-candles', getHistoricalCandles);
router.all('/backtest-run', (req, res) => res.status(410).json({ error: 'Use the /ws/replay WebSocket to control pipeline playback.' }));
router.post('/live/candles', async (req, res) => {
  const token = process.env.LIVE_INGEST_TOKEN;
  if (!token) return res.status(503).json({ error: 'Live candle ingestion is not configured' });
  const supplied = Buffer.from(req.get('authorization') || '');
  const expected = Buffer.from(`Bearer ${token}`);
  if (supplied.length !== expected.length || !timingSafeEqual(supplied, expected)) return res.sendStatus(401);
  const candles = req.body.candles;
  if (!Array.isArray(candles) || !candles.length || candles.length > 1024
      || candles.some(c => !c || !Number.isFinite(Date.parse(c.timestamp)))) {
    return res.status(400).json({ error: 'Provide 1-1024 chronological closed candles' });
  }
  try { res.json({ candles: await live.ingest(candles) }); }
  catch (error) { res.status(400).json({ error: error.message }); }
});
module.exports = router;
