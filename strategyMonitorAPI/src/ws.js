const { WebSocketServer } = require('ws');
const { ReplaySession } = require('./services/replay.session');
const live = require('./services/live.service');

function attachWebSockets(server) {
  const replay = new WebSocketServer({ noServer: true, maxPayload: 4096 });
  const online = new WebSocketServer({ noServer: true, maxPayload: 4096 });
  server.on('upgrade', (req, socket, head) => {
    const pathname = new URL(req.url, 'http://localhost').pathname;
    const target = pathname === '/ws/replay' ? replay : pathname === '/ws/live' ? online : null;
    if (!target || target.clients.size >= 4) { socket.destroy(); return; }
    target.handleUpgrade(req, socket, head, ws => target.emit('connection', ws, req));
  });
  replay.on('connection', ws => {
    const session = new ReplaySession(ws);
    session.status();
    ws.on('message', async data => {
      try { await session.command(JSON.parse(data.toString())); }
      catch (error) { session.send('error', { message: error.message }); }
    });
    ws.on('close', () => session.stop(false));
    ws.on('error', () => session.stop(false));
  });
  online.on('connection', ws => live.subscribe(ws));
  // Dead tabs must not retain inference processes indefinitely.
  for (const wss of [replay, online]) {
    wss.on('connection', ws => { ws.alive = true; ws.on('pong', () => { ws.alive = true; }); });
  }
  const heartbeat = setInterval(() => {
    for (const wss of [replay, online]) for (const ws of wss.clients) {
      if (!ws.alive) ws.terminate(); else { ws.alive = false; ws.ping(); }
    }
  }, 30000);
  heartbeat.unref();
  let closed = false;
  return () => { if (closed) return; closed = true; clearInterval(heartbeat); for (const wss of [replay, online]) { for (const ws of wss.clients) ws.terminate(); wss.close(); } live.close(); };
}
module.exports = { attachWebSockets };
