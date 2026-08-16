const RawUnderlyingCandle = require('../models/rawUnderlyingCandles.model');
const RawOptionCandle = require('../models/rawOptionCandles.model');
const MarketSymbol = require('../models/marketSymbols.model');
const { sequelize } = require('../config/database');
const { Op } = require('sequelize');

/**
 * Dynamically return Sequelize Model based on table name
 */
const getModelForTable = (tableName) => {
  if (!tableName) return RawUnderlyingCandle;
  const name = String(tableName).toLowerCase().trim();
  if (name === 'raw_option_candles' || name === 'rawoptioncandle') return RawOptionCandle;
  if (name === 'market_symbols' || name === 'marketsymbol') return MarketSymbol;
  if (name === 'raw_underlying_candles' || name === 'rawunderlyingcandle') return RawUnderlyingCandle;

  for (const modelName of Object.keys(sequelize.models)) {
    const model = sequelize.models[modelName];
    if (model.tableName && model.tableName.toLowerCase() === name) {
      return model;
    }
  }
  return RawUnderlyingCandle;
};

const { calculateSessionProgress } = require('../utils/sessionProgress.helper');

/**
 * Bulk insert candles into raw_underlying_candles PostgreSQL table
 */
const bulkInsertCandles = async (candles = []) => {
  if (!candles || candles.length === 0) return [];

  const formattedRecords = candles.map((c) => {
    const candleTimestamp = new Date(c.timestamp);
    const sessionInfo = calculateSessionProgress(candleTimestamp);

    return {
      symbol: String(c.symbol || '').trim(),
      token: c.token ? String(c.token).trim() : (c.symboltoken ? String(c.symboltoken).trim() : null),
      interval: String(c.interval || 'ONE_MINUTE').trim(),
      timestamp: candleTimestamp,
      open: Number(c.open),
      high: Number(c.high),
      low: Number(c.low),
      close: Number(c.close),
      volume: Number(c.volume),
      session_progress_percent: sessionInfo.session_progress_percent,
      is_muhurat: sessionInfo.is_muhurat
    };
  });

  // Bulk create in chunks of 2000 records
  const chunkSize = 2000;
  const savedRecords = [];

  for (let i = 0; i < formattedRecords.length; i += chunkSize) {
    const chunk = formattedRecords.slice(i, i + chunkSize);
    const result = await RawUnderlyingCandle.bulkCreate(chunk, {
      ignoreDuplicates: true,
      logging: false
    });
    savedRecords.push(...result);
  }

  return savedRecords;
};

/**
 * Read stored candles with filter, sorting, pagination, and search across any table
 */
const getCandles = async ({
  symbol,
  token,
  interval,
  fromdate,
  todate,
  limit = 100,
  offset = 0,
  sort = 'timestamp',
  order = 'DESC',
  searchColumn,
  searchQuery,
  exactMatch,
  table
}) => {
  const Model = getModelForTable(table);
  const whereClause = {};

  if (symbol && Model.rawAttributes.symbol) {
    whereClause.symbol = symbol;
  }

  if (token) {
    if (Model.rawAttributes.token) whereClause.token = token;
    else if (Model.rawAttributes.instrument_token) whereClause.instrument_token = token;
  }

  if (interval && Model.rawAttributes.interval) {
    whereClause.interval = interval;
  }

  if (fromdate || todate) {
    const timeCol = Model.rawAttributes.timestamp ? 'timestamp' : (Model.rawAttributes.createdAt ? 'createdAt' : null);
    if (timeCol) {
      whereClause[timeCol] = {};
      if (fromdate) whereClause[timeCol][Op.gte] = new Date(fromdate);
      if (todate) whereClause[timeCol][Op.lte] = new Date(todate);
    }
  }

  // Server-side column search filter
  if (searchColumn && searchQuery !== undefined && searchQuery !== '') {
    const queryStr = String(searchQuery).trim();
    const isExact = exactMatch === true || exactMatch === 'true';

    let actualCol = searchColumn;
    if (searchColumn === 'token' && !Model.rawAttributes.token && Model.rawAttributes.instrument_token) {
      actualCol = 'instrument_token';
    }

    if (Model.rawAttributes[actualCol]) {
      const attrType = Model.rawAttributes[actualCol].type.key || '';
      if (attrType === 'STRING' || attrType === 'TEXT') {
        if (isExact) {
          whereClause[actualCol] = { [Op.iLike]: queryStr };
        } else {
          whereClause[actualCol] = { [Op.iLike]: `%${queryStr}%` };
        }
      } else if (attrType === 'BIGINT' || attrType === 'INTEGER' || attrType === 'DECIMAL' || attrType === 'FLOAT' || attrType === 'NUMBER') {
        const numVal = Number(queryStr);
        if (!isNaN(numVal)) {
          whereClause[actualCol] = numVal;
        }
      } else {
        whereClause[actualCol] = queryStr;
      }
    }
  }

  const attributes = Object.keys(Model.rawAttributes);
  const sortCol = attributes.includes(sort)
    ? sort
    : (attributes.includes('id') ? 'id' : (attributes.includes('timestamp') ? 'timestamp' : attributes[0]));
  const sortDir = String(order).toUpperCase() === 'ASC' ? 'ASC' : 'DESC';

  const { count, rows } = await Model.findAndCountAll({
    where: whereClause,
    order: [[sortCol, sortDir]],
    limit: parseInt(limit, 10),
    offset: parseInt(offset, 10)
  });

  return { count, rows };
};

/**
 * Delete candles/records matching specific criteria across any target table
 */
const deleteCandles = async ({ symbol, token, interval, fromdate, todate, searchColumn, searchQuery, exactMatch, table }) => {
  const Model = getModelForTable(table);
  const tableName = Model.tableName || table;
  const whereClause = {};

  if (symbol && Model.rawAttributes.symbol) {
    whereClause.symbol = symbol;
  }

  if (token) {
    if (Model.rawAttributes.token) whereClause.token = token;
    else if (Model.rawAttributes.instrument_token) whereClause.instrument_token = token;
  }

  if (interval && Model.rawAttributes.interval) {
    whereClause.interval = interval;
  }

  if (fromdate || todate) {
    const timeCol = Model.rawAttributes.timestamp ? 'timestamp' : (Model.rawAttributes.createdAt ? 'createdAt' : null);
    if (timeCol) {
      whereClause[timeCol] = {};
      if (fromdate) whereClause[timeCol][Op.gte] = new Date(fromdate);
      if (todate) whereClause[timeCol][Op.lte] = new Date(todate);
    }
  }

  if (searchColumn && searchQuery !== undefined && searchQuery !== '') {
    const queryStr = String(searchQuery).trim();
    const isExact = exactMatch === true || exactMatch === 'true';

    let actualCol = searchColumn;
    if (searchColumn === 'token' && !Model.rawAttributes.token && Model.rawAttributes.instrument_token) {
      actualCol = 'instrument_token';
    }

    if (Model.rawAttributes[actualCol]) {
      const attrType = Model.rawAttributes[actualCol].type.key || '';
      if (attrType === 'STRING' || attrType === 'TEXT') {
        if (isExact) {
          whereClause[actualCol] = { [Op.iLike]: queryStr };
        } else {
          whereClause[actualCol] = { [Op.iLike]: `%${queryStr}%` };
        }
      } else if (attrType === 'BIGINT' || attrType === 'INTEGER' || attrType === 'DECIMAL' || attrType === 'FLOAT' || attrType === 'NUMBER') {
        const numVal = Number(queryStr);
        if (!isNaN(numVal)) {
          whereClause[actualCol] = numVal;
        }
      } else {
        whereClause[actualCol] = queryStr;
      }
    }
  }

  // If no search/filter criteria provided (Format Whole Table), truncate or delete all rows in target table
  if (Object.keys(whereClause).length === 0) {
    try {
      await sequelize.query(`TRUNCATE TABLE "${tableName}" CASCADE;`);
      return 1;
    } catch (err) {
      return await Model.destroy({ where: {}, truncate: true });
    }
  }

  return await Model.destroy({
    where: whereClause
  });
};

/**
 * Delete all candles for a specific instrument symbol
 */
const deleteInstrument = async (symbol) => {
  if (!symbol) return 0;
  return await RawUnderlyingCandle.destroy({
    where: { symbol }
  });
};

/**
 * Delete / Truncate ALL user tables in the entire PostgreSQL database
 */
const deleteAllCandles = async () => {
  try {
    const [tables] = await sequelize.query(`
      SELECT table_name 
      FROM information_schema.tables 
      WHERE table_schema = 'public' 
        AND table_type = 'BASE TABLE'
        AND table_name NOT LIKE '_timescaledb_%'
        AND table_name NOT LIKE 'spatial_ref_sys%';
    `);

    let totalDeleted = 0;
    for (const t of tables) {
      try {
        await sequelize.query(`TRUNCATE TABLE "${t.table_name}" CASCADE;`);
        totalDeleted += 1;
        console.log(`[Repository] Truncated table: ${t.table_name}`);
      } catch (err) {
        console.warn(`[Repository] Failed to truncate table ${t.table_name}:`, err.message);
      }
    }
    return totalDeleted;
  } catch (error) {
    console.error('[Repository] deleteAllCandles error:', error.message);
    return await RawUnderlyingCandle.destroy({ where: {}, truncate: true });
  }
};

module.exports = {
  bulkInsertCandles,
  getCandles,
  deleteCandles,
  deleteInstrument,
  deleteAllCandles
};
