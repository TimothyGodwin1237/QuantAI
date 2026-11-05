const db = require('../config/db');

/**
 * Resolves active expiry and loads real historical option premium candles from raw_option_candles table.
 *
 * @param {Object} params
 * @param {string} [params.symbol='NIFTY']
 * @param {string} [params.option_type='CALL'] - CALL, PUT, CE, PE
 * @param {number|string} params.strike - Strike price (e.g. 26550)
 * @param {string} params.timestamp - Exact candle timestamp in ISO format
 * @param {string} [params.expiry_date] - Optional explicit expiry date (YYYY-MM-DD)
 */
async function loadOptionCandles({ symbol = 'NIFTY', option_type = 'CALL', strike, timestamp, expiry_date }) {
  if (!strike || isNaN(Number(strike))) {
    throw new Error('Valid strike price is required');
  }
  if (!timestamp || isNaN(Date.parse(timestamp))) {
    throw new Error('Valid ISO timestamp is required');
  }

  // Normalize option_type (CALL / PUT / CE / PE)
  let normType = String(option_type).toUpperCase();
  if (normType === 'CE') normType = 'CALL';
  if (normType === 'PE') normType = 'PUT';
  if (normType !== 'CALL' && normType !== 'PUT') {
    throw new Error('option_type must be CALL, PUT, CE, or PE');
  }

  const numStrike = Number(strike);
  const targetDate = new Date(timestamp);
  
  // Calculate Asia/Kolkata date boundaries for the session
  const istOffset = 5.5 * 60 * 60 * 1000;
  const istDate = new Date(targetDate.getTime() + istOffset);
  const sessionDateStr = istDate.toISOString().slice(0, 10); // YYYY-MM-DD
  const sessionStart = new Date(`${sessionDateStr}T00:00:00+05:30`).toISOString();
  const sessionEnd = new Date(`${sessionDateStr}T23:59:59+05:30`).toISOString();

  let resolvedExpiry = expiry_date;

  // If expiry_date is not passed, resolve from raw_option_candles
  if (!resolvedExpiry) {
    // 1. Try finding expiry at the exact candle timestamp first
    const exactExp = await db.query(
      `SELECT expiry_date::text AS expiry_date
       FROM raw_option_candles
       WHERE symbol = $1 AND timestamp = $2
       ORDER BY expiry_date ASC
       LIMIT 1`,
      [symbol, targetDate.toISOString()]
    );

    if (exactExp.rows.length > 0) {
      resolvedExpiry = exactExp.rows[0].expiry_date;
    } else {
      // 2. Fall back to finding the active expiry for that trading day
      const sessionExp = await db.query(
        `SELECT expiry_date::text AS expiry_date
         FROM raw_option_candles
         WHERE symbol = $1
           AND timestamp >= $2 AND timestamp <= $3
         ORDER BY expiry_date ASC
         LIMIT 1`,
        [symbol, sessionStart, sessionEnd]
      );
      if (sessionExp.rows.length > 0) {
        resolvedExpiry = sessionExp.rows[0].expiry_date;
      }
    }
  }

  if (!resolvedExpiry) {
    // 3. Fallback: find nearest future expiry
    const futureExp = await db.query(
      `SELECT expiry_date::text AS expiry_date
       FROM raw_option_candles
       WHERE symbol = $1
         AND expiry_date >= $2::date
       ORDER BY expiry_date ASC
       LIMIT 1`,
      [symbol, sessionDateStr]
    );
    if (futureExp.rows.length > 0) {
      resolvedExpiry = futureExp.rows[0].expiry_date;
    }
  }

  if (!resolvedExpiry) {
    throw new Error(`No option contract expiry found for ${symbol} on ${sessionDateStr}`);
  }

  // Load the option candles for this contract during this trading session
  const result = await db.query(
    `SELECT
       timestamp,
       open::float AS open,
       high::float AS high,
       low::float AS low,
       close::float AS close,
       volume::bigint AS volume,
       open_interest::bigint AS open_interest,
       implied_volatility::float AS implied_volatility,
       strike::float AS strike,
       option_type,
       expiry_date::text AS expiry_date
     FROM raw_option_candles
     WHERE symbol = $1
       AND option_type = $2
       AND strike = $3
       AND expiry_date = $4::date
       AND timestamp >= $5 AND timestamp <= $6
     ORDER BY timestamp ASC`,
    [symbol, normType, numStrike, resolvedExpiry, sessionStart, sessionEnd]
  );

  const candles = result.rows.map(r => ({
    timestamp: new Date(r.timestamp).toISOString(),
    open: Number(r.open),
    high: Number(r.high),
    low: Number(r.low),
    close: Number(r.close),
    volume: Number(r.volume || 0),
    open_interest: r.open_interest != null ? Number(r.open_interest) : null,
    implied_volatility: r.implied_volatility != null ? Number(r.implied_volatility) : null,
    strike: Number(r.strike),
    option_type: r.option_type,
    expiry_date: r.expiry_date
  }));

  // Identify matching option candle at the exact index timestamp
  const targetTime = targetDate.getTime();
  const matchingCandle = candles.find(c => new Date(c.timestamp).getTime() === targetTime) || null;

  return {
    symbol,
    option_type: normType,
    strike: numStrike,
    expiry_date: resolvedExpiry,
    session_date: sessionDateStr,
    total_candles: candles.length,
    matching_candle: matchingCandle,
    candles
  };
}

module.exports = { loadOptionCandles };

