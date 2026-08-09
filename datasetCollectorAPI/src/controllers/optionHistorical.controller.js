const {
  fetchSingleChunkOptionCandles,
  generate30DayChunks,
  seedPreviousCandlesFromDB
} = require('../collectors/optionHistorical.collector');
const {
  bulkInsertOptionCandles,
  getOptionCandles,
  deleteOptionCandles
} = require('../repositories/rawOptionCandles.repository');

/**
 * POST /api/option-historical/fetch - Direct fetch from DhanHQ without saving
 */
const fetchOptionCandlesHandler = async (req, res) => {
  try {
    const params = req.body || req.query || {};
    const candles = await fetchSingleChunkOptionCandles(params);
    return res.status(200).json({
      status: true,
      count: candles.length,
      data: candles
    });
  } catch (error) {
    console.error('[OptionController] fetchOptionCandles error:', error.message);
    return res.status(500).json({ status: false, error: error.message });
  }
};

/**
 * POST /api/option-historical/collect - Sequential collection with 30-day chunks running both CALL and PUT
 */
const collectOptionCandlesHandler = async (req, res) => {
  try {
    const params = req.body || {};
    const {
      symbol = 'NIFTY',
      securityId = '13',
      expiryFlag = 'WEEK',
      expiryCode = 1,
      fromdate,
      todate,
      fromDate,
      toDate,
      strikeRange = 0
    } = params;

    const startStr = fromDate || fromdate;
    const endStr = toDate || todate;

    if (!startStr || !endStr) {
      return res.status(400).json({
        status: false,
        error: 'fromDate and toDate are required.'
      });
    }

    const parsedStrikeRange = parseInt(strikeRange, 10);
    if (isNaN(parsedStrikeRange) || parsedStrikeRange < 0 || parsedStrikeRange > 10) {
      return res.status(400).json({
        status: false,
        error: 'Validation Error: strikeRange must be an integer between 0 and 10.'
      });
    }

    const chunks = generate30DayChunks(startStr, endStr);
    let totalFetched = 0;
    let totalInserted = 0;
    let totalApiCalls = 0;
    const logs = [];

    // Seed cache before sequential processing
    await seedPreviousCandlesFromDB();

    for (let i = 0; i < chunks.length; i++) {
      const chunk = chunks[i];

      // Execute CALL & PUT sequentially for this chunk and each strike
      for (let offset = -parsedStrikeRange; offset <= parsedStrikeRange; offset++) {
        const strikeLabel = offset === 0 ? 'ATM' : offset > 0 ? `ATM+${offset}` : `ATM${offset}`;

        for (const optionType of ['CALL', 'PUT']) {
          totalApiCalls++;
          try {
            const candles = await fetchSingleChunkOptionCandles({
              symbol,
              securityId,
              expiryFlag,
              expiryCode,
              drvOptionType: optionType,
              strike: strikeLabel,
              fromDate: chunk.fromDate,
              toDate: chunk.toDate
            });

            if (candles && candles.length > 0) {
              const savedRecords = await bulkInsertOptionCandles(candles);
              totalFetched += candles.length;
              totalInserted += savedRecords.length;

              logs.push({
                chunk: i + 1,
                totalChunks: chunks.length,
                strike: strikeLabel,
                optionType,
                range: `${chunk.fromDate} to ${chunk.toDate}`,
                fetched: candles.length,
                inserted: savedRecords.length,
                status: 'SUCCESS'
              });
            } else {
              logs.push({
                chunk: i + 1,
                totalChunks: chunks.length,
                strike: strikeLabel,
                optionType,
                range: `${chunk.fromDate} to ${chunk.toDate}`,
                fetched: 0,
                inserted: 0,
                status: 'EMPTY'
              });
            }
          } catch (err) {
            console.error(`[OptionController] Chunk ${i + 1} (${strikeLabel} ${optionType}) Error:`, err.message);
            logs.push({
              chunk: i + 1,
              totalChunks: chunks.length,
              strike: strikeLabel,
              optionType,
              range: `${chunk.fromDate} to ${chunk.toDate}`,
              fetched: 0,
              inserted: 0,
              status: 'FAILED',
              error: err.message
            });
          }

          // Throttle 300ms delay between API calls
          await new Promise((res) => setTimeout(res, 300));
        }
      }
    }

    return res.status(200).json({
      status: true,
      result: {
        symbol,
        securityId,
        expiryFlag,
        expiryCode,
        totalChunks: chunks.length,
        totalApiCalls,
        totalFetched,
        totalInserted,
        logs
      }
    });
  } catch (error) {
    console.error('[OptionController] collectOptionCandles error:', error.message);
    return res.status(500).json({ status: false, error: error.message });
  }
};

/**
 * GET /api/option-historical/stored - Read stored option candles from DB
 */
const getStoredOptionCandlesHandler = async (req, res) => {
  try {
    const result = await getOptionCandles(req.query);
    return res.status(200).json({
      status: true,
      count: result.count,
      returned: result.rows.length,
      data: result.rows
    });
  } catch (error) {
    console.error('[OptionController] getStoredOptionCandles error:', error.message);
    return res.status(500).json({ status: false, error: error.message });
  }
};

/**
 * DELETE /api/option-historical/candles - Delete option candles matching filter
 */
const deleteOptionCandlesHandler = async (req, res) => {
  try {
    const deletedCount = await deleteOptionCandles(req.body || req.query);
    return res.status(200).json({
      status: true,
      message: `Successfully deleted ${deletedCount} option candle records.`,
      deletedCount
    });
  } catch (error) {
    console.error('[OptionController] deleteOptionCandles error:', error.message);
    return res.status(500).json({ status: false, error: error.message });
  }
};

module.exports = {
  fetchOptionCandles: fetchOptionCandlesHandler,
  collectOptionCandles: collectOptionCandlesHandler,
  getStoredOptionCandles: getStoredOptionCandlesHandler,
  deleteOptionCandles: deleteOptionCandlesHandler
};
