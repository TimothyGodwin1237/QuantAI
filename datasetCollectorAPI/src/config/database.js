const { Sequelize } = require('sequelize');
require('dotenv').config();

const sequelize = new Sequelize(
  process.env.DB_NAME || 'trading_market_data',
  process.env.DB_USER || 'root',
  process.env.DB_PASSWORD || 'root',
  {
    host: process.env.DB_HOST || 'localhost',
    port: parseInt(process.env.DB_PORT, 10) || 5432,
    dialect: 'postgres',
    logging: process.env.NODE_ENV === 'development' ? console.log : false,
    pool: {
      max: 10,
      min: 0,
      acquire: 30000,
      idle: 10000
    }
  }
);

const testConnection = async () => {
  try {
    await sequelize.authenticate();
    console.log('[Database] PostgreSQL/TimescaleDB connection established successfully.');
  } catch (error) {
    console.error('[Database] Unable to connect to PostgreSQL database:', error.message);
    throw error;
  }
};

const ensureHypertables = async () => {
  const tables = ['raw_underlying_candles', 'raw_option_candles'];
  for (const table of tables) {
    try {
      // 1. Drop primary key constraint so TimescaleDB can partition by timestamp
      await sequelize.query(`ALTER TABLE ${table} DROP CONSTRAINT IF EXISTS ${table}_pkey;`);
      
      // 2. Ensure new columns exist if table was previously created
      await sequelize.query(`ALTER TABLE ${table} ADD COLUMN IF NOT EXISTS session_progress_percent DECIMAL(6, 2);`);
      await sequelize.query(`ALTER TABLE ${table} ADD COLUMN IF NOT EXISTS is_muhurat BOOLEAN NOT NULL DEFAULT FALSE;`);

      // 3. Convert to hypertable (if_not_exists safely skips if already converted)
      await sequelize.query(`SELECT create_hypertable('${table}', 'timestamp', if_not_exists => TRUE, migrate_data => TRUE);`);
      
      console.log(`[Database] Verified/Converted ${table} as TimescaleDB Hypertable.`);
    } catch (err) {
      // Ignore notices about already being a hypertable
      if (!err.message.includes('already a hypertable')) {
        console.warn(`[Database] Warning ensuring hypertable for ${table}:`, err.message);
      }
    }
  }
};

module.exports = {
  sequelize,
  testConnection,
  ensureHypertables
};
