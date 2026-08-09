const WebSocket = require('ws');
const { fetchSingleChunkCandles, generate90DayChunks } = require('./collectors/historical.collector');
const { fetchSingleChunkOptionCandles, generate30DayChunks, seedPreviousCandlesFromDB } = require('./collectors/optionHistorical.collector');
const repository = require('./repositories/rawUnderlyingCandles.repository');
const optionRepository = require('./repositories/rawOptionCandles.repository');

let wss = null;

/**
 * Initialize WebSocket Server attached to HTTP Server
 */
const initWebSocketServer = (server) => {
  wss = new WebSocket.Server({ server, path: '/ws/historical' });

  console.log('[WebSocket] Server initialized at path /ws/historical');

  wss.on('connection', (ws) => {
    console.log('[WebSocket] Client connected.');

    ws.on('message', async (message) => {
      try {
        const data = JSON.parse(message.toString());
        if (data.action === 'START_COLLECTION') {
          ws.isCancelled = false;
          await handleStartCollection(ws, data.payload);
        } else if (data.action === 'START_OPTION_COLLECTION') {
          ws.isCancelled = false;
          await handleStartOptionCollection(ws, data.payload);
        } else if (data.action === 'STOP_COLLECTION' || data.action === 'STOP_OPTION_COLLECTION') {
          ws.isCancelled = true;
          ws.send(JSON.stringify({ type: 'INFO', message: 'Cancellation requested. Stopping after current chunk...' }));
        }
      } catch (err) {
        console.error('[WebSocket] Message processing error:', err.message);
        ws.send(JSON.stringify({ type: 'ERROR', message: err.message }));
      }
    });

    ws.on('close', () => {
      console.log('[WebSocket] Client disconnected.');
    });
  });
};

/**
 * Handle sequential 90-day chunk historical collection streaming over WebSocket
 * Call Chunk 1 -> Insert Chunk 1 into DB -> Broadcast live WS progress -> AFTER completion, proceed to Chunk 2...
 */
const handleStartCollection = async (ws, payload) => {
  const { exchange = 'NSE_EQ', symbol, token, symboltoken, securityId, interval = 'ONE_MINUTE', fromdate, todate, fromDate, toDate, instrumenttype, instrument } = payload;
  const targetToken = securityId || token || symboltoken;
  const startStr = fromDate || fromdate;
  const endStr = toDate || todate;

  if (!targetToken || !startStr || !endStr) {
    ws.send(JSON.stringify({
      type: 'ERROR',
      message: 'Missing required fields: securityId / token, fromdate, and todate are required.'
    }));
    return;
  }

  const chunks = generate90DayChunks(startStr, endStr);
  const totalChunks = chunks.length;

  console.log('Downloading Historical Data');

  ws.send(JSON.stringify({
    type: 'INIT',
    data: {
      symbol: symbol || targetToken,
      interval,
      totalChunks,
      fromdate: startStr,
      todate: endStr,
      message: `Initialized DhanHQ 90-day chunk historical pipeline for ${symbol || targetToken}. Total chunks: ${totalChunks}.`
    }
  }));

  let totalFetched = 0;
  let totalInserted = 0;

  for (let i = 0; i < chunks.length; i++) {
    // Check if client disconnected mid-way or cancelled
    if (ws.readyState !== WebSocket.OPEN || ws.isCancelled) {
      console.warn('[WebSocket] Connection closed or cancelled mid-pipeline. Stopping collection loop.');
      break;
    }

    const chunk = chunks[i];
    console.log(`Downloading Chunk ${i + 1} of ${totalChunks}`);

    ws.send(JSON.stringify({
      type: 'CHUNK_START',
      data: {
        chunkIndex: i + 1,
        totalChunks,
        chunkLabel: chunk.label,
        fromdate: chunk.fromDate,
        todate: chunk.toDate,
        progressPercent: Math.round((i / totalChunks) * 100),
        message: `Step ${i + 1}/${totalChunks} [${chunk.label}]: Fetching DhanHQ candles (${chunk.fromDate} to ${chunk.toDate})...`
      }
    }));

    try {
      // 1. Download single 90-day chunk from DhanHQ API
      const candles = await fetchSingleChunkCandles({
        exchange,
        symbol: symbol || targetToken,
        token: targetToken,
        interval,
        instrumenttype,
        instrument,
        fromDate: chunk.fromDate,
        toDate: chunk.toDate
      });

      let insertedCount = 0;
      if (candles && candles.length > 0) {
        // 2. Immediately bulk insert candles into PostgreSQL DB
        const savedRecords = await repository.bulkInsertCandles(candles);
        insertedCount = savedRecords.length;

        totalFetched += candles.length;
        totalInserted += insertedCount;
        console.log(`Inserted ${insertedCount.toLocaleString()} Records`);
      }

      const progressPercent = Math.round(((i + 1) / totalChunks) * 100);

      // 3. Send real-time progress update over WebSocket to client
      ws.send(JSON.stringify({
        type: 'PROGRESS',
        data: {
          status: 'RUNNING',
          chunkIndex: i + 1,
          totalChunks,
          chunkLabel: chunk.label,
          chunkFetched: candles ? candles.length : 0,
          chunkInserted: insertedCount,
          totalFetched,
          totalInserted,
          progressPercent,
          currentDate: chunk.toDate,
          time: new Date().toLocaleTimeString(),
          message: `Step ${i + 1}/${totalChunks} [${chunk.label}]: Downloaded ${candles ? candles.length : 0} & Saved ${insertedCount} candles into PostgreSQL DB.`
        }
      }));

      // Throttle 300ms delay between chunks to respect API rate limits
      if (i < chunks.length - 1) {
        await new Promise((res) => setTimeout(res, 300));
      }
    } catch (err) {
      console.error(`[WebSocket] Chunk ${i + 1}/${totalChunks} (${chunk.label}) Error:`, err.message);
      ws.send(JSON.stringify({
        type: 'CHUNK_ERROR',
        data: {
          chunkIndex: i + 1,
          totalChunks,
          chunkLabel: chunk.label,
          error: err.message,
          message: `Step ${i + 1}/${totalChunks} [${chunk.label}] Warning: ${err.message}`
        }
      }));
    }
  }

  console.log('Historical Download Completed');

  if (ws.readyState === WebSocket.OPEN) {
    if (ws.isCancelled) {
      ws.send(JSON.stringify({
        type: 'CANCELLED',
        data: {
          status: 'CANCELLED',
          totalFetched,
          totalInserted,
          totalChunks,
          progressPercent: Math.round((totalChunks ? 100 : 0)),
          time: new Date().toLocaleTimeString(),
          message: `Pipeline Cancelled. Inserted: ${totalInserted.toLocaleString()} candles.`
        }
      }));
    } else {
      ws.send(JSON.stringify({
        type: 'COMPLETE',
        data: {
          status: 'COMPLETED',
          totalFetched,
          totalInserted,
          totalChunks,
          progressPercent: 100,
          time: new Date().toLocaleTimeString(),
          message: `Pipeline Completed Successfully! Total inserted: ${totalInserted.toLocaleString()} candles across ${totalChunks} 90-day chunks.`
        }
      }));
    }
  }
};

/**
 * Handle sequential 30-day chunk option historical collection streaming over WebSocket
 * For every chunk: execute CALL -> insert DB -> broadcast WS -> execute PUT -> insert DB -> broadcast WS
 */
const handleStartOptionCollection = async (ws, payload) => {
  const { symbol = 'NIFTY', securityId = '13', expiryFlag = 'WEEK', expiryCode = 1, fromdate, todate, fromDate, toDate, strikeRange = 0 } = payload;
  const targetToken = String(securityId || '13').trim();
  const startStr = fromDate || fromdate;
  const endStr = toDate || todate;

  if (!startStr || !endStr) {
    ws.send(JSON.stringify({
      type: 'ERROR',
      message: 'Missing required fields: securityId, fromdate, and todate are required.'
    }));
    return;
  }

  const parsedStrikeRange = parseInt(strikeRange, 10);
  if (isNaN(parsedStrikeRange) || parsedStrikeRange < 0 || parsedStrikeRange > 10) {
    ws.send(JSON.stringify({
      type: 'ERROR',
      message: 'Validation Error: strikeRange must be an integer between 0 and 10.'
    }));
    return;
  }

  const chunks = generate30DayChunks(startStr, endStr);
  const totalChunks = chunks.length;
  const totalStrikes = (parsedStrikeRange * 2) + 1;
  const totalCombinations = totalStrikes * 2;
  const totalSteps = totalChunks * totalCombinations; // Strikes * CALL and PUT for each chunk

  console.log(`[OptionWS] Starting Option Collection for ${symbol} (${expiryFlag} ${expiryCode}). Total chunks: ${totalChunks}`);
  console.log(`[OptionWS] Strike Range: ±${parsedStrikeRange}`);
  console.log(`[OptionWS] Strike Count: ${totalStrikes}`);
  console.log(`[OptionWS] Option Types: CALL, PUT`);
  console.log(`[OptionWS] Total combinations per chunk: ${totalCombinations}`);

  ws.send(JSON.stringify({
    type: 'INIT',
    data: {
      symbol,
      securityId: targetToken,
      expiryFlag,
      expiryCode,
      totalChunks,
      totalSteps,
      fromdate: startStr,
      todate: endStr,
      message: `Initialized DhanHQ Option rolling charts pipeline for ${symbol} (${expiryFlag} ExpiryCode:${expiryCode}). Total 30-day chunks: ${totalChunks}. Strike Range: ±${parsedStrikeRange}`
    }
  }));

  let totalFetched = 0;
  let totalInserted = 0;
  let totalApiCalls = 0;
  let currentStep = 0;
  
  // Seed the cache from the database before starting the collection pipeline
  await seedPreviousCandlesFromDB();
  
  const startTime = Date.now();

  for (let i = 0; i < totalChunks; i++) {
    if (ws.readyState !== WebSocket.OPEN || ws.isCancelled) {
      console.warn('[OptionWS] Connection closed or cancelled mid-pipeline. Stopping collection loop.');
      break;
    }

    const chunk = chunks[i];

    for (let offset = -parsedStrikeRange; offset <= parsedStrikeRange; offset++) {
      const strikeLabel = offset === 0 ? 'ATM' : offset > 0 ? `ATM+${offset}` : `ATM${offset}`;

      for (const optionType of ['CALL', 'PUT']) {
        if (ws.readyState !== WebSocket.OPEN || ws.isCancelled) break;

        currentStep++;
        totalApiCalls++;

        const progressPercent = Math.round((currentStep / totalSteps) * 100);

        ws.send(JSON.stringify({
          type: 'CHUNK_START',
          data: {
            chunkIndex: i + 1,
            totalChunks,
            currentStep,
            totalSteps,
            optionType,
            expiryFlag,
            expiryCode,
            strike: strikeLabel,
            chunkLabel: chunk.label,
            fromdate: chunk.fromDate,
            todate: chunk.toDate,
            progressPercent,
            message: `Step ${currentStep}/${totalSteps} [Chunk ${i + 1}/${totalChunks} - ${strikeLabel} ${optionType}]: Fetching DhanHQ rolling options (${chunk.fromDate} to ${chunk.toDate})...`
          }
        }));

        try {
          console.log(`[OptionWS] Fetching ${optionType} ${strikeLabel} for chunk ${i + 1}`);
          const candles = await fetchSingleChunkOptionCandles({
            symbol,
            securityId: targetToken,
            expiryFlag,
            expiryCode,
            drvOptionType: optionType,
            strike: strikeLabel,
            fromDate: chunk.fromDate,
            toDate: chunk.toDate
          });

          let insertedCount = 0;
          let fetchedCount = 0;
          if (candles && candles.length > 0) {
            fetchedCount = candles.length;
            const savedRecords = await optionRepository.bulkInsertOptionCandles(candles);
            insertedCount = savedRecords.length;
          }
          totalFetched += fetchedCount;
          totalInserted += insertedCount;

        const elapsedMs = Date.now() - startTime;
        const avgMsPerStep = elapsedMs / currentStep;
        const remainingSteps = totalSteps - currentStep;
        const estRemainingSec = Math.round((avgMsPerStep * remainingSteps) / 1000);

          ws.send(JSON.stringify({
            type: 'PROGRESS',
            data: {
              chunkIndex: i + 1,
              totalChunks,
              currentStep,
              totalSteps,
              optionType,
              strike: strikeLabel,
              totalFetched,
              totalInserted,
              totalApiCalls,
              progressPercent,
              estRemainingSec,
              message: `Step ${currentStep}/${totalSteps} Success: Fetched ${fetchedCount}, Inserted ${insertedCount} ${strikeLabel} ${optionType} candles. Total DB Inserted: ${totalInserted.toLocaleString()}`
            }
          }));

        } catch (err) {
          console.error(`[OptionWS] Step ${currentStep} (${strikeLabel} ${optionType}) Error:`, err.message);
          
          ws.send(JSON.stringify({
            type: 'CHUNK_ERROR',
            data: {
              chunkIndex: i + 1,
              totalChunks,
              currentStep,
              totalSteps,
              optionType,
              error: err.message,
              message: `Step ${currentStep}/${totalSteps} [${chunk.label} ${strikeLabel} ${optionType}] Warning: ${err.message}`
            }
          }));
        }

        // Rate limit 300ms delay
        await new Promise((res) => setTimeout(res, 300));
      }
    }
  }

  const totalTimeSec = parseFloat(((Date.now() - startTime) / 1000).toFixed(1));

  if (ws.readyState === WebSocket.OPEN) {
    if (ws.isCancelled) {
      ws.send(JSON.stringify({
        type: 'CANCELLED',
        data: {
          status: 'CANCELLED',
          symbol,
          expiryFlag,
          expiryCode,
          totalFetched,
          totalInserted,
          totalChunks,
          totalApiCalls,
          totalTimeSec,
          progressPercent: Math.round((totalSteps ? (currentStep / totalSteps) * 100 : 0)),
          time: new Date().toLocaleTimeString(),
          message: `Option Collection Cancelled! Inserted ${totalInserted.toLocaleString()} rows.`
        }
      }));
    } else {
      ws.send(JSON.stringify({
        type: 'COMPLETE',
        data: {
          status: 'COMPLETED',
          symbol,
          expiryFlag,
          expiryCode,
          totalFetched,
          totalInserted,
          totalChunks,
          totalApiCalls,
          totalTimeSec,
          progressPercent: 100,
          time: new Date().toLocaleTimeString(),
          message: `Option Collection Completed Successfully! Inserted ${totalInserted.toLocaleString()} rows (${totalFetched.toLocaleString()} received) across ${totalApiCalls} API calls in ${totalTimeSec}s.`
        }
      }));
    }
  }
};

module.exports = {
  initWebSocketServer
};
