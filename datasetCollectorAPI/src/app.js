const express = require('express');
const cors = require('cors');
const historicalRoutes = require('./routes/historical.routes');
const optionHistoricalRoutes = require('./routes/optionHistorical.routes');
const symbolsRoutes = require('./routes/symbols.routes');
const RawUnderlyingCandle = require('./models/rawUnderlyingCandles.model');
const RawOptionCandle = require('./models/rawOptionCandles.model');
const MarketSymbol = require('./models/marketSymbols.model');
const { loginDhan } = require('./controllers/symbols.controller');
const { getDhanSessionStatus } = require('./config/dhan');

const app = express();

// Middlewares
app.use(cors());
app.use(express.json({ limit: '50mb' }));
app.use(express.urlencoded({ extended: true, limit: '50mb' }));

// Health Check
app.get(['/', '/health'], (req, res) => {
  res.status(200).json({
    status: true,
    service: 'datasetCollectorAPI',
    dhanEngine: 'DhanHQ API v2',
    timestamp: new Date().toISOString(),
    uptime: process.uptime()
  });
});

// Auth Login Route
app.post('/api/auth/login', loginDhan);

// Settings Status Endpoint
app.get('/api/settings/status', async (req, res) => {
  try {
    const totalCandles = await RawUnderlyingCandle.count();
    const totalOptionCandles = await RawOptionCandle.count();
    const totalInstruments = await MarketSymbol.count();
    const session = getDhanSessionStatus();

    return res.status(200).json({
      status: true,
      backendUrl: 'http://localhost:3000',
      backendStatus: 'ONLINE',
      databaseStatus: 'CONNECTED',
      dhanStatus: session.authenticated ? 'ACTIVE' : 'READY',
      smartApiStatus: 'ACTIVE',
      serverStatus: 'OPERATIONAL',
      uptime: process.uptime(),
      timestamp: new Date().toISOString(),
      session,
      metrics: {
        totalInstruments: totalInstruments || 0,
        totalCandles: totalCandles + totalOptionCandles,
        databaseSize: `${((totalCandles + totalOptionCandles) * 0.0002).toFixed(1)} MB`,
        lastCollectionTime: new Date().toISOString(),
        todayCollectionCount: totalCandles + totalOptionCandles
      }
    });
  } catch (err) {
    return res.status(200).json({
      status: true,
      backendUrl: 'http://localhost:3000',
      backendStatus: 'ONLINE',
      databaseStatus: 'DISCONNECTED',
      dhanStatus: 'READY',
      smartApiStatus: 'ACTIVE',
      serverStatus: 'OPERATIONAL',
      uptime: process.uptime(),
      timestamp: new Date().toISOString(),
      metrics: {
        totalInstruments: 0,
        totalCandles: 0,
        databaseSize: '0 MB',
        lastCollectionTime: new Date().toISOString(),
        todayCollectionCount: 0
      }
    });
  }
});

// API Routes
app.use('/api/historical', historicalRoutes);
app.use('/api/option-historical', optionHistoricalRoutes);
app.use('/api/database', historicalRoutes);
app.use('/api/symbols', symbolsRoutes);
app.use('/api/instruments', symbolsRoutes);

// 404 Handler
app.use((req, res) => {
  res.status(404).json({
    status: false,
    error: `Route ${req.method} ${req.url} not found`
  });
});

// Global Error Handler
app.use((err, req, res, next) => {
  console.error('[App Error]', err);
  res.status(err.status || 500).json({
    status: false,
    error: err.message || 'Internal Server Error'
  });
});

module.exports = app;
