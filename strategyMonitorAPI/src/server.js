const express = require('express');
const cors = require('cors');
require('dotenv').config();

const apiRoutes = require('./routes/api.routes');
const signalsService = require('./services/signals.service');
const db = require('./config/db');

const app = express();
const PORT = parseInt(process.env.PORT || '3002', 10);

// Middleware
app.use(cors({
  origin: '*',
  methods: ['GET', 'POST', 'OPTIONS'],
  allowedHeaders: ['Content-Type', 'Authorization'],
}));

app.use(express.json({ limit: '10mb' }));
app.use(express.urlencoded({ extended: true, limit: '10mb' }));

// Request logger
app.use((req, res, next) => {
  const start = Date.now();
  res.on('finish', () => {
    const duration = Date.now() - start;
    console.log(`[strategyMonitorAPI] ${req.method} ${req.originalUrl} -> ${res.statusCode} (${duration}ms)`);
  });
  next();
});

// Mount API routes
app.use('/api', apiRoutes);

// Root greeting
app.get('/', (req, res) => {
  res.json({
    name: 'Strategy Monitor API',
    status: 'online',
    port: PORT,
    endpoints: {
      health: '/api/health',
      dateBounds: '/api/date-bounds',
      historicalCandles: '/api/historical-candles?from_date=2024-08-08&to_date=2024-08-12',
      backtestRun: '/api/backtest-run',
    },
  });
});

// 404 handler
app.use((req, res) => {
  res.status(404).json({
    success: false,
    error: `Endpoint not found: ${req.method} ${req.url}`,
  });
});

// Error handling middleware
app.use((err, req, res, next) => {
  console.error('[Unhandled Server Error]', err);
  res.status(500).json({
    success: false,
    error: 'Internal Server Error',
    message: err.message,
  });
});

// Start Server strictly on port 3002
app.listen(PORT, async () => {
  console.log(`====================================================`);
  console.log(`⚡ Strategy Monitor API listening strictly on port ${PORT}`);
  console.log(`📡 URL: http://localhost:${PORT}`);
  console.log(`====================================================`);

  // Asynchronously test DB and warm up model artifacts
  try {
    const health = await db.testConnection();
    if (health.connected) {
      console.log(`[DB] Connected successfully to PostgreSQL (total candles: ${health.candleCount})`);
    } else {
      console.warn(`[DB] Database warning: ${health.error}`);
    }
  } catch (err) {
    console.error('[DB] Connection check failed:', err.message);
  }

  try {
    await signalsService.loadModelArtifacts();
  } catch (err) {
    console.error('[Signals] Failed to warm up model artifacts:', err.message);
  }
});
