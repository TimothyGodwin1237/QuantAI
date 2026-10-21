const { Pool } = require('pg');
require('dotenv').config();

const pool = new Pool({
  host: process.env.DB_HOST || 'localhost',
  port: parseInt(process.env.DB_PORT || '5432', 10),
  database: process.env.DB_NAME || 'trading_market_data',
  user: process.env.DB_USER || 'root',
  password: process.env.DB_PASSWORD || 'root',
  max: 10,
  idleTimeoutMillis: 30000,
  connectionTimeoutMillis: 5000,
});

pool.on('error', (err) => {
  console.error('[DB Pool Error]', err.message);
});

const query = async (text, params) => {
  const start = Date.now();
  const res = await pool.query(text, params);
  const duration = Date.now() - start;
  // console.log(`[DB Query] executed in ${duration}ms, rows: ${res.rowCount}`);
  return res;
};

const testConnection = async () => {
  try {
    const res = await pool.query('SELECT NOW() AS current_time, COUNT(*) AS candle_count FROM raw_underlying_candles;');
    return {
      connected: true,
      timestamp: res.rows[0].current_time,
      candleCount: parseInt(res.rows[0].candle_count, 10),
    };
  } catch (err) {
    return {
      connected: false,
      error: err.message,
    };
  }
};

module.exports = {
  pool,
  query,
  testConnection,
};
