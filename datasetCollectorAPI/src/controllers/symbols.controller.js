const symbolsService = require('../services/symbols.service');
const { authenticateDhan, getDhanSessionStatus } = require('../config/dhan');

/**
 * GET /api/symbols - Search & list market symbols for autocomplete dropdown
 */
const getSymbolsHandler = async (req, res, next) => {
  try {
    const { q, search, exch_seg, instrumenttype, type, limit, offset } = req.query;
    const searchQuery = q || search;

    const result = await symbolsService.getStoredSymbols({
      search: searchQuery,
      exch_seg,
      instrumenttype: instrumenttype || type,
      limit: limit || 50,
      offset: offset || 0
    });

    return res.status(200).json({
      status: true,
      count: result.count,
      returned: result.rows.length,
      data: result.rows
    });
  } catch (error) {
    console.error('[SymbolsController] getSymbols error:', error.message);
    return res.status(500).json({ status: false, error: error.message });
  }
};

/**
 * GET /api/symbols/count - Get total stored market symbols count
 */
const getSymbolsCountHandler = async (req, res, next) => {
  try {
    const total = await symbolsService.getSymbolsCount();
    return res.status(200).json({ status: true, count: total });
  } catch (error) {
    console.error('[SymbolsController] getSymbolsCount error:', error.message);
    return res.status(500).json({ status: false, count: 0, error: error.message });
  }
};

/**
 * POST /api/symbols/refetch - Truncate market_symbols table, fetch fresh Scrip Master from DhanHQ, & bulk insert
 */
const refetchSymbolsHandler = async (req, res, next) => {
  try {
    console.log('[SymbolsController] Initiating market_symbols refetch & sync with DhanHQ Scrip Master...');
    const result = await symbolsService.refetchMarketSymbols();

    return res.status(200).json({
      status: true,
      message: `Successfully cleared table market_symbols and inserted ${result.insertedCount.toLocaleString()} symbols from DhanHQ.`,
      result
    });
  } catch (error) {
    console.error('[SymbolsController] refetchSymbols error:', error.message);
    return res.status(500).json({ status: false, error: error.message });
  }
};

/**
 * POST /api/auth/login or POST /api/symbols/login - Trigger DhanHQ authentication
 */
const loginDhanHandler = async (req, res, next) => {
  try {
    console.log('[SymbolsController] Login requested for DhanHQ...');
    const token = await authenticateDhan(true);
    const session = getDhanSessionStatus();

    return res.status(200).json({
      status: true,
      message: 'Successfully authenticated with DhanHQ API',
      token,
      session
    });
  } catch (error) {
    console.error('[SymbolsController] loginDhan error:', error.message);
    return res.status(401).json({
      status: false,
      error: error.message || 'Authentication with DhanHQ failed'
    });
  }
};

module.exports = {
  getSymbols: getSymbolsHandler,
  getSymbolsCount: getSymbolsCountHandler,
  refetchSymbols: refetchSymbolsHandler,
  loginDhan: loginDhanHandler
};
