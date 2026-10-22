const http = require('node:http');
const express = require('express');
const cors = require('cors');
const path = require('node:path');
require('dotenv').config({ path: path.resolve(__dirname, '../.env') });
const routes = require('./routes/api.routes');
const { attachWebSockets } = require('./ws');
const db = require('./config/db');
const PORT = 3002;
function createServer() {
  const app = express();
  app.use(cors());
  app.use(express.json({ limit: '2mb' }));
  app.use('/api', routes);
  app.get('/', (req, res) => res.json({ name: 'Strategy Monitor API', replay: '/ws/replay', live: '/ws/live' }));
  const server = http.createServer(app);
  const closeSockets = attachWebSockets(server);
  server.on('close', closeSockets);
  server.shutdown = callback => { closeSockets(); server.close(callback); };
  return server;
}
if (require.main === module) {
  const server = createServer();
  server.on('error', error => { console.error(`Cannot start Strategy Monitor API on required port ${PORT}: ${error.message}`); process.exitCode = 1; });
  server.listen(PORT, () => console.log(`Strategy Monitor API listening on ${PORT}`));
  for (const signal of ['SIGINT', 'SIGTERM']) process.once(signal, () => {
    server.shutdown(() => db.pool.end().finally(() => process.exit(0)));
  });
}
module.exports = { createServer, PORT };
