const db = require('../config/db');
const signalsService = require('../services/signals.service');

const parseDateRange = (fromStr, toStr) => {
  let fromDate;
  let toDate;

  if (!fromStr) {
    // Default to test set start: 2025-08-01
    fromDate = new Date('2025-08-01T00:00:00.000Z');
  } else {
    // If string is YYYY-MM-DD
    const cleanFrom = String(fromStr).trim();
    if (/^\d{4}-\d{2}-\d{2}$/.test(cleanFrom)) {
      fromDate = new Date(`${cleanFrom}T00:00:00.000Z`);
    } else {
      fromDate = new Date(cleanFrom);
    }
  }

  if (!toStr) {
    // Default to 5 days later: 2025-08-06
    toDate = new Date(fromDate.getTime() + 5 * 24 * 60 * 60 * 1000);
    toDate.setUTCHours(23, 59, 59, 999);
  } else {
    const cleanTo = String(toStr).trim();
    if (/^\d{4}-\d{2}-\d{2}$/.test(cleanTo)) {
      toDate = new Date(`${cleanTo}T23:59:59.999Z`);
    } else {
      toDate = new Date(cleanTo);
    }
  }

  return { fromDate, toDate };
};

const getHistoricalCandles = async (req, res) => {
  try {
    // Ensure signals model index is loaded
    await signalsService.loadModelArtifacts();

    const params = { ...req.query, ...req.body };
    const symbol = (params.symbol || 'NIFTY').toUpperCase().trim();
    const fromStr = params.from_date || params.fromDate || params.from;
    const toStr = params.to_date || params.toDate || params.to;
    const limit = parseInt(params.limit || '15000', 10);
    const filterSignalsOnly = params.signals_only === 'true' || params.signals_only === true;

    const { fromDate, toDate } = parseDateRange(fromStr, toStr);

    if (isNaN(fromDate.getTime()) || isNaN(toDate.getTime())) {
      return res.status(400).json({
        success: false,
        error: 'Invalid from_date or to_date format. Please use YYYY-MM-DD or ISO 8601.',
      });
    }

    const queryText = `
      SELECT 
        timestamp,
        open::float AS open,
        high::float AS high,
        low::float AS low,
        close::float AS close,
        volume::bigint AS volume
      FROM raw_underlying_candles
      WHERE symbol = $1
        AND timestamp >= $2
        AND timestamp <= $3
      ORDER BY timestamp ASC
      LIMIT $4;
    `;

    const result = await db.query(queryText, [
      symbol,
      fromDate.toISOString(),
      toDate.toISOString(),
      limit,
    ]);

    const rawRows = result.rows;
    let callCount = 0;
    let putCount = 0;
    let noTradeCount = 0;

    let periodHigh = -Infinity;
    let periodLow = Infinity;

    const enrichedCandles = rawRows.map((row) => {
      const sig = signalsService.getSignalForTimestamp(row.timestamp);
      const signalName = sig ? sig.signal : 'NO_TRADE';
      const prediction = sig ? sig.prediction : 2;

      if (signalName === 'CALL') callCount++;
      else if (signalName === 'PUT') putCount++;
      else noTradeCount++;

      if (row.high > periodHigh) periodHigh = row.high;
      if (row.low < periodLow) periodLow = row.low;

      return {
        timestamp: row.timestamp instanceof Date ? row.timestamp.toISOString() : new Date(row.timestamp).toISOString(),
        open: typeof row.open === 'number' ? row.open : parseFloat(row.open) || 0,
        high: typeof row.high === 'number' ? row.high : parseFloat(row.high) || 0,
        low: typeof row.low === 'number' ? row.low : parseFloat(row.low) || 0,
        close: typeof row.close === 'number' ? row.close : parseFloat(row.close) || 0,
        volume: typeof row.volume === 'number' ? row.volume : parseInt(row.volume, 10) || 0,
        ai_signal: signalName,
        prediction: prediction,
        move_score: sig?.move_score !== null && sig?.move_score !== undefined ? parseFloat(sig.move_score) : null,
        call_score: sig?.call_score !== null && sig?.call_score !== undefined ? parseFloat(sig.call_score) : null,
        signal_source: sig?.source_partition || (sig ? 'Entry AI Model' : 'No Model Prediction (Pre-Lookback)'),
        signal_file: sig?.source_file || null,
        decision_reason: sig?.decision_reason || 'Outside model lookback/evaluation window',
        model_name: signalsService.modelInfo?.run_id || 'model_20_10_2026_161105_982113',
      };
    });

    const outputCandles = filterSignalsOnly
      ? enrichedCandles.filter((c) => c.ai_signal !== 'NO_TRADE')
      : enrichedCandles;

    const startPrice = enrichedCandles.length > 0 ? enrichedCandles[0].open : 0;
    const endPrice = enrichedCandles.length > 0 ? enrichedCandles[enrichedCandles.length - 1].close : 0;
    const priceChange = endPrice - startPrice;
    const priceChangePct = startPrice > 0 ? (priceChange / startPrice) * 100 : 0;

    // Filter signals list for quick UI highlights
    const signalEvents = enrichedCandles.filter((c) => c.ai_signal === 'CALL' || c.ai_signal === 'PUT');

    // Aggregate by Day for Day View
    const dailyMap = new Map();
    for (const c of enrichedCandles) {
      const dayKey = c.timestamp.split('T')[0];
      if (!dailyMap.has(dayKey)) {
        dailyMap.set(dayKey, {
          date: dayKey,
          totalCandles: 0,
          open: c.open,
          high: c.high,
          low: c.low,
          close: c.close,
          volume: 0,
          callCount: 0,
          putCount: 0,
          noTradeCount: 0,
          totalSignals: 0,
          signals: [],
        });
      }
      const day = dailyMap.get(dayKey);
      day.totalCandles++;
      day.close = c.close;
      if (c.high > day.high) day.high = c.high;
      if (c.low < day.low) day.low = c.low;
      day.volume += c.volume || 0;
      if (c.ai_signal === 'CALL') {
        day.callCount++;
        day.totalSignals++;
        day.signals.push({ time: c.timestamp, signal: 'CALL', price: c.close, move_score: c.move_score, call_score: c.call_score });
      } else if (c.ai_signal === 'PUT') {
        day.putCount++;
        day.totalSignals++;
        day.signals.push({ time: c.timestamp, signal: 'PUT', price: c.close, move_score: c.move_score, call_score: c.call_score });
      } else {
        day.noTradeCount++;
      }
    }

    const dailySummaries = Array.from(dailyMap.values()).map((d) => ({
      ...d,
      priceChange: parseFloat((d.close - d.open).toFixed(2)),
      priceChangePct: d.open > 0 ? parseFloat((((d.close - d.open) / d.open) * 100).toFixed(2)) : 0,
    }));

    return res.json({
      success: true,
      symbol,
      fromDate: fromDate.toISOString(),
      toDate: toDate.toISOString(),
      totalCandles: enrichedCandles.length,
      returnedCandles: outputCandles.length,
      aiModelMeta: {
        modelRunId: signalsService.modelInfo?.run_id || 'model_20_10_2026_161105_982113',
        architecture: 'Two-Stage Binary XGBoost (Stage 1 Breakout Move + Stage 2 Direction)',
        thresholds: {
          moveThreshold: 0.50,
          callThreshold: 0.8305,
          putThreshold: 0.8421,
          minimumMargin: 0.15,
        },
        sourceFiles: ['validation_predictions.csv', 'test_predictions.csv'],
        dataSource: 'raw_underlying_candles (PostgreSQL / TimescaleDB)',
        description: 'Classifications evaluated from quantEngine/artifacts/entry_ai.',
      },
      summary: {
        totalCandles: enrichedCandles.length,
        callCount,
        putCount,
        noTradeCount,
        totalSignals: callCount + putCount,
        startPrice: parseFloat(startPrice.toFixed(2)),
        endPrice: parseFloat(endPrice.toFixed(2)),
        highPrice: periodHigh === -Infinity ? 0 : parseFloat(periodHigh.toFixed(2)),
        lowPrice: periodLow === Infinity ? 0 : parseFloat(periodLow.toFixed(2)),
        priceChange: parseFloat(priceChange.toFixed(2)),
        priceChangePct: parseFloat(priceChangePct.toFixed(2)),
      },
      dailySummaries,
      signalEvents: signalEvents.map((s) => ({
        timestamp: s.timestamp,
        signal: s.ai_signal,
        price: s.close,
        move_score: s.move_score,
        call_score: s.call_score,
        source: s.signal_source,
        reason: s.decision_reason,
      })),
      candles: outputCandles,
    });
  } catch (err) {
    console.error('[CandlesController Error]', err);
    return res.status(500).json({
      success: false,
      error: 'Failed to query historical candles',
      message: err.message,
    });
  }
};

module.exports = {
  getHistoricalCandles,
};
