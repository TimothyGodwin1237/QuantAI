const { fetchSingleChunkCandles, generate90DayChunks } = require('../collectors/historical.collector');
const repository = require('../repositories/rawUnderlyingCandles.repository');

/**
 * Fetch historical candles for a single range without saving
 */
const fetchHistoricalCandles = async (params) => {
  return await fetchSingleChunkCandles(params);
};

/**
 * Fetch historical candles sequentially using 90-day chunks:
 * User Requests (e.g. 2023-01-01 to 2025-01-01) -> Automatically split into 90-day chunks
 * -> Download Chunk -> Insert into Database -> Next Chunk -> Continue -> Finished
 */
const collectAndSaveCandles = async (params) => {
  console.log('Downloading Historical Data');
  
  const fromdate = params.fromdate || params.fromDate;
  const todate = params.todate || params.toDate;

  const chunks = generate90DayChunks(fromdate, todate);
  const targetSymbol = params.symbol || params.token || params.symboltoken || params.securityId;

  console.log(`[HistoricalService] Starting sequential 90-day chunk collection for ${targetSymbol}. Total chunks: ${chunks.length}`);

  let totalFetched = 0;
  let totalInserted = 0;
  const chunkLogs = [];

  for (let i = 0; i < chunks.length; i++) {
    const chunk = chunks[i];
    console.log(`Downloading Chunk ${i + 1} of ${chunks.length}`);
    console.log(`[HistoricalService] Step ${i + 1}/${chunks.length}: Downloading chunk range (${chunk.fromDate} to ${chunk.toDate})...`);

    try {
      // 1. Download single 90-day chunk from DhanHQ API
      const candles = await fetchSingleChunkCandles({
        ...params,
        fromDate: chunk.fromDate,
        toDate: chunk.toDate
      });

      if (candles && candles.length > 0) {
        // 2. Insert into Database immediately before processing next chunk
        const savedRecords = await repository.bulkInsertCandles(candles);
        const insertedCount = savedRecords.length;

        totalFetched += candles.length;
        totalInserted += insertedCount;

        console.log(`Inserted ${insertedCount.toLocaleString()} Records`);
        console.log(`[HistoricalService] Step ${i + 1}/${chunks.length} Completed: Downloaded ${candles.length.toLocaleString()} & Saved ${insertedCount.toLocaleString()} candles for range ${chunk.label}.`);

        chunkLogs.push({
          chunk: i + 1,
          totalChunks: chunks.length,
          label: chunk.label,
          range: `${chunk.fromDate} to ${chunk.toDate}`,
          fetched: candles.length,
          inserted: insertedCount,
          status: 'SUCCESS'
        });
      } else {
        console.log(`[HistoricalService] Step ${i + 1}/${chunks.length}: No candles returned for chunk ${chunk.label}.`);
        chunkLogs.push({
          chunk: i + 1,
          totalChunks: chunks.length,
          label: chunk.label,
          range: `${chunk.fromDate} to ${chunk.toDate}`,
          fetched: 0,
          inserted: 0,
          status: 'EMPTY'
        });
      }

      // Short delay between chunks to adhere to DhanHQ rate limits
      if (i < chunks.length - 1) {
        await new Promise((res) => setTimeout(res, 300));
      }
    } catch (err) {
      console.error(`[HistoricalService] Step ${i + 1}/${chunks.length} (${chunk.label}) Error:`, err.message);
      chunkLogs.push({
        chunk: i + 1,
        totalChunks: chunks.length,
        label: chunk.label,
        range: `${chunk.fromDate} to ${chunk.toDate}`,
        fetched: 0,
        inserted: 0,
        status: 'FAILED',
        error: err.message
      });
    }
  }

  console.log('Historical Download Completed');

  return {
    count: totalFetched,
    inserted: totalInserted,
    totalChunks: chunks.length,
    symbol: targetSymbol,
    interval: params.interval || 'ONE_MINUTE',
    logs: chunkLogs,
    message: `Successfully downloaded and saved ${totalInserted.toLocaleString()} records across ${chunks.length} 90-day chunks.`
  };
};

/**
 * Read stored candles from database
 */
const getStoredCandles = async (filter) => {
  return await repository.getCandles(filter);
};

/**
 * Delete candles matching filters
 */
const deleteStoredCandles = async (filter) => {
  return await repository.deleteCandles(filter);
};

/**
 * Delete all candles for an instrument
 */
const deleteStoredInstrument = async (symbol) => {
  return await repository.deleteInstrument(symbol);
};

/**
 * Delete all candles in database
 */
const deleteAllStoredCandles = async () => {
  return await repository.deleteAllCandles();
};

module.exports = {
  fetchHistoricalCandles,
  collectAndSaveCandles,
  getStoredCandles,
  deleteStoredCandles,
  deleteStoredInstrument,
  deleteAllStoredCandles
};
