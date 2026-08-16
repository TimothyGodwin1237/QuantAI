const RawOptionCandle = require('../models/rawOptionCandles.model');
const { sequelize } = require('../config/database');
const { Op } = require('sequelize');

const { calculateSessionProgress } = require('../utils/sessionProgress.helper');

/**
 * Bulk insert option candles into raw_option_candles PostgreSQL table
 */
const bulkInsertOptionCandles = async (candles = []) => {
  if (!candles || candles.length === 0) return [];

  const formattedRecords = candles.map((c) => {
    const candleTimestamp = new Date(c.timestamp);
    const sessionInfo = calculateSessionProgress(candleTimestamp);

    return {
      instrument_token: c.instrument_token ? String(c.instrument_token).trim() : null,
      symbol: String(c.symbol || '').trim(),
      underlying: c.underlying ? String(c.underlying).trim() : String(c.symbol || '').trim(),
      exchange: c.exchange ? String(c.exchange).trim() : 'NSE_FNO',
      expiry_flag: c.expiry_flag ? String(c.expiry_flag).trim() : 'WEEK',
      expiry_code: c.expiry_code !== undefined ? parseInt(c.expiry_code, 10) : 1,
      expiry_date: c.expiry_date ? String(c.expiry_date).split(' ')[0] : null,
      strike: c.strike !== undefined && c.strike !== null ? Number(c.strike) : null,
      option_type: String(c.option_type || 'CALL').trim().toUpperCase(),
      timestamp: candleTimestamp,
      days_to_expiry: c.days_to_expiry !== undefined && c.days_to_expiry !== null ? Number(c.days_to_expiry) : null,
      days_to_expiry_percent: c.days_to_expiry_percent !== undefined && c.days_to_expiry_percent !== null ? Number(c.days_to_expiry_percent) : null,
      expiry_progress_percent: c.expiry_progress_percent !== undefined && c.expiry_progress_percent !== null ? Number(c.expiry_progress_percent) : null,
      underlying_close: c.underlying_close !== undefined && c.underlying_close !== null ? Number(c.underlying_close) : null,
      open: Number(c.open || 0),
      high: Number(c.high || 0),
      low: Number(c.low || 0),
      close: Number(c.close || 0),
      volume: c.volume !== undefined ? parseInt(c.volume, 10) : 0,
      open_interest: c.open_interest !== undefined ? parseInt(c.open_interest, 10) : 0,
      change_in_oi: c.change_in_oi !== undefined && c.change_in_oi !== null ? parseInt(c.change_in_oi, 10) : null,
      implied_volatility: c.implied_volatility !== undefined && c.implied_volatility !== null ? Number(c.implied_volatility) : null,
      atm_distance: c.atm_distance !== undefined && c.atm_distance !== null ? Number(c.atm_distance) : null,
      moneyness: c.moneyness !== undefined && c.moneyness !== null ? Number(c.moneyness) : null,
      candle_range: c.candle_range !== undefined && c.candle_range !== null ? Number(c.candle_range) : null,
      premium_return: c.premium_return !== undefined && c.premium_return !== null ? Number(c.premium_return) : null,
      spot_return: c.spot_return !== undefined && c.spot_return !== null ? Number(c.spot_return) : null,
      oi_change_percent: c.oi_change_percent !== undefined && c.oi_change_percent !== null ? Number(c.oi_change_percent) : null,
      session_progress_percent: sessionInfo.session_progress_percent,
      is_muhurat: sessionInfo.is_muhurat
    };
  });

  // Bulk create in chunks of 2000 records
  const chunkSize = 2000;
  const savedRecords = [];

  for (let i = 0; i < formattedRecords.length; i += chunkSize) {
    const chunk = formattedRecords.slice(i, i + chunkSize);
    const result = await RawOptionCandle.bulkCreate(chunk, {
      ignoreDuplicates: true,
      logging: false
    });
    savedRecords.push(...result);
  }

  return savedRecords;
};

/**
 * Read stored option candles with filters, sorting, and pagination
 */
const getOptionCandles = async ({
  symbol,
  underlying,
  option_type,
  expiry_flag,
  expiry_code,
  fromdate,
  todate,
  limit = 100,
  offset = 0,
  sort = 'timestamp',
  order = 'DESC'
}) => {
  const whereClause = {};

  if (symbol) whereClause.symbol = symbol;
  if (underlying) whereClause.underlying = underlying;
  if (option_type) whereClause.option_type = String(option_type).toUpperCase();
  if (expiry_flag) whereClause.expiry_flag = expiry_flag;
  if (expiry_code !== undefined && expiry_code !== null) whereClause.expiry_code = parseInt(expiry_code, 10);

  if (fromdate || todate) {
    whereClause.timestamp = {};
    if (fromdate) whereClause.timestamp[Op.gte] = new Date(fromdate);
    if (todate) whereClause.timestamp[Op.lte] = new Date(todate);
  }

  const validSortColumns = ['timestamp', 'symbol', 'strike', 'option_type', 'open', 'high', 'low', 'close', 'volume', 'open_interest', 'id'];
  const sortCol = validSortColumns.includes(sort) ? sort : 'timestamp';
  const sortDir = String(order).toUpperCase() === 'ASC' ? 'ASC' : 'DESC';

  const { count, rows } = await RawOptionCandle.findAndCountAll({
    where: whereClause,
    order: [[sortCol, sortDir]],
    limit: parseInt(limit, 10),
    offset: parseInt(offset, 10)
  });

  return { count, rows };
};

/**
 * Delete stored option candles matching filters
 */
const deleteOptionCandles = async ({ symbol, option_type, fromdate, todate }) => {
  const whereClause = {};

  if (symbol) whereClause.symbol = symbol;
  if (option_type) whereClause.option_type = String(option_type).toUpperCase();
  if (fromdate || todate) {
    whereClause.timestamp = {};
    if (fromdate) whereClause.timestamp[Op.gte] = new Date(fromdate);
    if (todate) whereClause.timestamp[Op.lte] = new Date(todate);
  }

  return await RawOptionCandle.destroy({ where: whereClause });
};

/**
 * Fetch the latest stored candle for every unique option contract.
 * Used for seeding the previousCandles cache on app restart.
 */
const getLatestCandlePerContract = async () => {
  const query = `
    SELECT DISTINCT ON (underlying, expiry_flag, expiry_code, option_type, strike)
      timestamp, underlying, expiry_flag, expiry_code, option_type, strike,
      underlying_close, open_interest, open, high, low, close, volume,
      implied_volatility, change_in_oi
    FROM raw_option_candles
    ORDER BY underlying, expiry_flag, expiry_code, option_type, strike, timestamp DESC;
  `;

  try {
    const [results] = await sequelize.query(query);
    return results;
  } catch (error) {
    console.error('[Repository] getLatestCandlePerContract error:', error.message);
    return [];
  }
};

module.exports = {
  bulkInsertOptionCandles,
  getOptionCandles,
  deleteOptionCandles,
  getLatestCandlePerContract
};
