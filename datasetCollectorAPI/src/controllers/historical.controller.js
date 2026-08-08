const {
  fetchHistoricalCandles,
  collectAndSaveCandles,
  getStoredCandles,
  deleteStoredCandles,
  deleteStoredInstrument,
  deleteAllStoredCandles
} = require('../services/historical.service');
const { sequelize } = require('../config/database');
const RawUnderlyingCandle = require('../models/rawUnderlyingCandles.model');
const RawOptionCandle = require('../models/rawOptionCandles.model');
const MarketSymbol = require('../models/marketSymbols.model');
const { Op } = require('sequelize');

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

/**
 * GET/POST /api/historical/dhan - Fetch candles directly from DhanHQ API
 */
const fetchDhanCandles = async (req, res, next) => {
  try {
    const params = {
      ...req.query,
      ...req.body
    };

    const targetToken = params.securityId || params.token || params.symboltoken;
    const startDate = params.fromDate || params.fromdate;
    const endDate = params.toDate || params.todate;

    if (!targetToken || !startDate || !endDate) {
      return res.status(400).json({
        status: false,
        error: 'Missing required parameters: securityId/token, fromDate, and toDate are required.'
      });
    }

    const candles = await fetchHistoricalCandles({
      exchange: params.exchange || 'NSE_EQ',
      symbol: params.symbol,
      token: targetToken,
      securityId: targetToken,
      interval: params.interval || 'ONE_MINUTE',
      fromDate: startDate,
      toDate: endDate
    });

    return res.status(200).json({
      status: true,
      count: candles.length,
      data: candles
    });
  } catch (error) {
    console.error('[HistoricalController] fetchDhanCandles error:', error.message);
    return res.status(500).json({
      status: false,
      error: error.message
    });
  }
};

/**
 * POST /api/historical/collect - Fetch from DhanHQ API with automatic 90-day chunking & save to DB
 */
const collectAndSaveCandlesHandler = async (req, res, next) => {
  try {
    const params = req.body || {};
    const targetToken = params.securityId || params.token || params.symboltoken;
    const startDate = params.fromDate || params.fromdate;
    const endDate = params.toDate || params.todate;

    if (!targetToken || !startDate || !endDate) {
      return res.status(400).json({
        status: false,
        error: 'Missing required parameters in request body: securityId/token, fromDate, and toDate are required.'
      });
    }

    const result = await collectAndSaveCandles({
      exchange: params.exchange || 'NSE_EQ',
      symbol: params.symbol || targetToken,
      token: targetToken,
      securityId: targetToken,
      interval: params.interval || 'ONE_MINUTE',
      fromDate: startDate,
      toDate: endDate,
      fromdate: startDate,
      todate: endDate
    });

    return res.status(200).json({
      status: true,
      result
    });
  } catch (error) {
    console.error('[HistoricalController] collectAndSaveCandles error:', error.message);
    return res.status(500).json({
      status: false,
      error: error.message
    });
  }
};

/**
 * GET /api/historical/stored or GET /api/database/candles - Read candles from database
 */
const getStoredCandlesHandler = async (req, res, next) => {
  try {
    const { symbol, interval, fromdate, todate, limit, offset, sort, order, searchColumn, searchQuery, exactMatch, table } = req.query;

    const result = await getStoredCandles({
      symbol,
      interval,
      fromdate,
      todate,
      limit,
      offset,
      sort,
      order,
      searchColumn,
      searchQuery,
      exactMatch,
      table
    });

    return res.status(200).json({
      status: true,
      count: result.count,
      returned: result.rows.length,
      data: result.rows
    });
  } catch (error) {
    console.error('[HistoricalController] getStoredCandles error:', error.message);
    return res.status(500).json({
      status: false,
      error: error.message
    });
  }
};

/**
 * POST /api/database/count - Get exact matching record count before deletion
 */
const getRecordCountHandler = async (req, res, next) => {
  try {
    const { symbol, interval, fromdate, todate, deleteType, searchColumn, searchQuery, exactMatch, table } = req.body || req.query;
    const targetTable = table || 'raw_underlying_candles';
    const Model = getModelForTable(targetTable);

    if (deleteType === 'ALL') {
      const total = await Model.count();
      return res.status(200).json({ status: true, count: total });
    }

    const whereClause = {};
    if (symbol && Model.rawAttributes.symbol) whereClause.symbol = symbol;
    if (interval && Model.rawAttributes.interval) whereClause.interval = interval;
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

    const count = await Model.count({ where: whereClause });
    return res.status(200).json({ status: true, count });
  } catch (error) {
    console.error('[HistoricalController] getRecordCount error:', error.message);
    return res.status(500).json({ status: false, count: 0, error: error.message });
  }
};

/**
 * GET /api/database/tables - Inspect PostgreSQL Database user-created tables & statistics
 */
const getDatabaseTablesHandler = async (req, res, next) => {
  try {
    const rawCandlesCount = await RawUnderlyingCandle.count().catch(() => 0);
    const rawOptionCount = await RawOptionCandle.count().catch(() => 0);
    const marketSymbolsCount = await MarketSymbol.count().catch(() => 0);

    // Query pg_stat_user_tables filtering for user tables only
    let tableStats = [];
    try {
      const [results] = await sequelize.query(`
        SELECT 
          relname AS table_name,
          n_live_tup AS row_estimate,
          pg_size_pretty(pg_total_relation_size(relid)) AS total_size,
          pg_size_pretty(pg_relation_size(relid)) AS table_size,
          pg_size_pretty(pg_indexes_size(relid)) AS index_size
        FROM pg_stat_user_tables
        WHERE schemaname = 'public' 
          AND relname NOT LIKE '_timescaledb_%' 
          AND relname NOT LIKE 'spatial_ref_sys%';
      `);
      tableStats = results;
    } catch (queryErr) {
      console.warn('[HistoricalController] pg_stat query failed, falling back:', queryErr.message);
    }

    tableStats = (tableStats || []).filter(t => 
      !t.table_name.startsWith('_timescaledb') && 
      !t.table_name.startsWith('spatial_ref') &&
      !t.table_name.includes('catalog')
    );

    if (tableStats.length === 0) {
      tableStats = [
        {
          table_name: 'raw_underlying_candles',
          row_estimate: rawCandlesCount,
          total_size: `${(rawCandlesCount * 0.0002).toFixed(2)} MB`,
          table_size: `${(rawCandlesCount * 0.00015).toFixed(2)} MB`,
          index_size: `${(rawCandlesCount * 0.00005).toFixed(2)} MB`,
          isHypertable: true,
          columnsCount: 9,
          primaryKey: 'id',
        },
        {
          table_name: 'raw_option_candles',
          row_estimate: rawOptionCount,
          total_size: `${(rawOptionCount * 0.00025).toFixed(2)} MB`,
          table_size: `${(rawOptionCount * 0.00020).toFixed(2)} MB`,
          index_size: `${(rawOptionCount * 0.00005).toFixed(2)} MB`,
          isHypertable: true,
          columnsCount: 17,
          primaryKey: 'id',
        }
      ];
    } else {
      tableStats = tableStats.map(t => {
        let count = parseInt(t.row_estimate, 10) || 0;
        if (t.table_name === 'raw_underlying_candles') count = rawCandlesCount;
        else if (t.table_name === 'raw_option_candles') count = rawOptionCount;
        else if (t.table_name === 'market_symbols') count = marketSymbolsCount;

        return {
          ...t,
          row_estimate: count,
          isHypertable: t.table_name === 'raw_underlying_candles' || t.table_name === 'raw_option_candles',
          columnsCount: t.table_name === 'raw_underlying_candles' ? 9 : (t.table_name === 'raw_option_candles' ? 17 : 5),
          primaryKey: 'id',
        };
      });
    }

    return res.status(200).json({
      status: true,
      databaseName: 'trading_market_data',
      tablesCount: tableStats.length,
      totalRecords: rawCandlesCount + rawOptionCount,
      tables: tableStats
    });
  } catch (error) {
    console.error('[HistoricalController] getDatabaseTables error:', error.message);
    return res.status(500).json({ status: false, error: error.message });
  }
};

/**
 * DELETE /api/database/candles or DELETE /api/historical/candles
 */
const deleteCandlesHandler = async (req, res, next) => {
  try {
    const filter = req.body || req.query;
    const deletedCount = await deleteStoredCandles(filter);

    return res.status(200).json({
      status: true,
      message: `Successfully deleted ${deletedCount} candle records from database.`,
      deletedCount
    });
  } catch (error) {
    console.error('[HistoricalController] deleteCandles error:', error.message);
    return res.status(500).json({
      status: false,
      error: error.message
    });
  }
};

/**
 * POST /api/database/batch-delete - Delete single or multi-selected record IDs
 */
const deleteBatchRecordsHandler = async (req, res, next) => {
  try {
    const { ids, table } = req.body;
    if (!ids || !Array.isArray(ids) || ids.length === 0) {
      return res.status(400).json({ status: false, error: 'ids array is required.' });
    }

    const targetTable = table || 'raw_underlying_candles';
    const Model = getModelForTable(targetTable);

    const primaryKey = Model.primaryKeyAttribute || (Model.rawAttributes.id ? 'id' : (Model.rawAttributes.token ? 'token' : 'id'));

    const deletedCount = await Model.destroy({
      where: {
        [primaryKey]: {
          [Op.in]: ids
        }
      }
    });

    return res.status(200).json({
      status: true,
      message: `Successfully deleted ${deletedCount} selected record(s) from table "${targetTable}".`,
      deletedCount
    });
  } catch (error) {
    console.error('[HistoricalController] deleteBatchRecords error:', error.message);
    return res.status(500).json({ status: false, error: error.message });
  }
};

/**
 * DELETE /api/database/instrument/:symbol or DELETE /api/historical/instrument/:symbol
 */
const deleteInstrumentHandler = async (req, res, next) => {
  try {
    const symbol = req.params.symbol || req.body.symbol;
    const deletedCount = await deleteStoredInstrument(symbol);

    return res.status(200).json({
      status: true,
      message: `Successfully deleted all data (${deletedCount} records) for instrument ${symbol}.`,
      deletedCount
    });
  } catch (error) {
    console.error('[HistoricalController] deleteInstrument error:', error.message);
    return res.status(500).json({
      status: false,
      error: error.message
    });
  }
};

/**
 * DELETE /api/database/all or DELETE /api/historical/all
 */
const deleteAllCandlesHandler = async (req, res, next) => {
  try {
    const deletedCount = await deleteAllStoredCandles();

    return res.status(200).json({
      status: true,
      message: 'Complete database has been wiped clean.',
      deletedCount
    });
  } catch (error) {
    console.error('[HistoricalController] deleteAllCandles error:', error.message);
    return res.status(500).json({
      status: false,
      error: error.message
    });
  }
};

module.exports = {
  fetchDhanCandles,
  fetchSmartAPICandles: fetchDhanCandles,
  collectAndSaveCandles: collectAndSaveCandlesHandler,
  getStoredCandles: getStoredCandlesHandler,
  getRecordCount: getRecordCountHandler,
  getDatabaseTables: getDatabaseTablesHandler,
  deleteCandles: deleteCandlesHandler,
  deleteBatchRecords: deleteBatchRecordsHandler,
  deleteInstrument: deleteInstrumentHandler,
  deleteAllCandles: deleteAllCandlesHandler
};
