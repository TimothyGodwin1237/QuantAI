require('dotenv').config();
const http = require('http');
const app = require('./app');
const { testConnection, sequelize, ensureHypertables } = require('./config/database');
const { authenticateDhan } = require('./config/dhan');
const { initWebSocketServer } = require('./ws');

// Ensure Models are loaded so Sequelize registers tables
require('./models/rawUnderlyingCandles.model');
require('./models/rawOptionCandles.model');
require('./models/marketSymbols.model');


const PORT = process.env.PORT || 3000;

async function startServer() {
  try {
    console.log('[Server] Initializing datasetCollectorAPI...');

    // 1. Database Connection & Sync
    await testConnection();
    await sequelize.sync({ alter: true });
    console.log('[Database] Sequelize models synchronized with PostgreSQL (alter mode — new columns added).');
    await ensureHypertables();


    // 2. DhanHQ Session Authentication (Generate TOTP -> Access Token -> Memory Store)
    try {
      await authenticateDhan();
    } catch (dhanError) {
      console.warn('[DhanAuth] Warning: Initial DhanHQ authentication failed on startup:', dhanError.message);
      console.warn('[DhanAuth] API requests will attempt authentication dynamically on demand.');
    }

    // 3. Create HTTP Server & Attach WebSocket Server
    const server = http.createServer(app);
    initWebSocketServer(server);

    // 4. Start Server Listening
    server.listen(PORT, () => {
      console.log(`====================================================`);
      console.log(`[Server] datasetCollectorAPI is running on port ${PORT}`);
      console.log(`[Server] WebSocket endpoint: ws://localhost:${PORT}/ws/historical`);
      console.log(`[Server] Health Check: http://localhost:${PORT}/health`);
      console.log(`====================================================`);
    });
  } catch (error) {
    console.error('[Server] Critical startup error:', error);
    process.exit(1);
  }
}

startServer();
