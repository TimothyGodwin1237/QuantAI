const { getDhanClient } = require('../config/dhan');
const { getExpiryDetails } = require('../utils/expiryUtils');
const { getLatestCandlePerContract } = require('../repositories/rawOptionCandles.repository');

// Module-scoped cache for previous candles. Key: underlying_expiryFlag_expiryCode_optionType_strike
const previousCandles = new Map();

/**
 * Seed the previousCandles cache from the database.
 * Run this once at the start of a collection pipeline to seamlessly handle application restarts.
 */
const seedPreviousCandlesFromDB = async () => {
  const latestCandles = await getLatestCandlePerContract();
  let seededCount = 0;
  for (const row of latestCandles) {
    const strikeNum = parseFloat(row.strike);
    const key = `${row.underlying}_${row.expiry_flag}_${row.expiry_code}_${row.option_type}_${strikeNum}`;
    previousCandles.set(key, row);
    seededCount++;
  }
  console.log(`[OptionCollector] Seeded ${seededCount} latest option contracts into cache for feature continuity.`);
};

/**
 * Generate <= 30-day date range sub-chunks between fromdate and todate
 * @param {string} fromdateStr - "YYYY-MM-DD" or "YYYY-MM-DD HH:MM"
 * @param {string} todateStr - "YYYY-MM-DD" or "YYYY-MM-DD HH:MM"
 * @returns {Array<{ fromDate: string, toDate: string, label: string }>} Array of <= 30 day sub-ranges
 */
const generate30DayChunks = (fromdateStr, todateStr) => {
  const parseDate = (str) => {
    if (!str) return new Date();
    const cleanStr = String(str).trim().split(' ')[0];
    const d = new Date(cleanStr);
    return isNaN(d.getTime()) ? new Date() : d;
  };

  const startDate = parseDate(fromdateStr);
  const endDate = parseDate(todateStr);

  const formatDateStr = (d) => {
    const pad = (n) => String(n).padStart(2, '0');
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  };

  if (startDate > endDate) {
    return [{
      fromDate: formatDateStr(startDate),
      toDate: formatDateStr(endDate),
      label: `${formatDateStr(startDate)} to ${formatDateStr(endDate)}`
    }];
  }

  const chunks = [];
  let currentStart = new Date(startDate.getTime());
  const maxChunkDays = 29; // 30 days inclusive

  while (currentStart <= endDate) {
    let currentEnd = new Date(currentStart.getTime() + maxChunkDays * 24 * 60 * 60 * 1000);
    if (currentEnd > endDate) {
      currentEnd = new Date(endDate.getTime());
    }

    const fromDateFormatted = formatDateStr(currentStart);
    const toDateFormatted = formatDateStr(currentEnd);

    chunks.push({
      fromDate: fromDateFormatted,
      toDate: toDateFormatted,
      label: `${fromDateFormatted} to ${toDateFormatted}`
    });

    // Move to next day after currentEnd
    currentStart = new Date(currentEnd.getTime() + 24 * 60 * 60 * 1000);
  }

  return chunks;
};

/**
 * Fetch rolling option historical candles for a single date range chunk (<= 30 days) from DhanHQ API v2
 */
const fetchSingleChunkOptionCandles = async ({
  symbol = 'NIFTY',
  securityId = '13',
  token,
  exchangeSegment,
  expiryFlag = 'WEEK',
  expiryCode = 1,
  drvOptionType = 'CALL',
  fromDate,
  toDate,
  fromdate,
  todate,
  interval = '1'
}) => {
  const targetToken = String(securityId || token || '13').trim();
  const startDateStr = fromDate || fromdate;
  const endDateStr = toDate || todate;

  if (!startDateStr || !endDateStr) {
    throw new Error('fromDate and toDate are required to fetch option historical candles.');
  }

  const dhanClient = await getDhanClient();

  // Determine exchange segment: BSE_FNO for SENSEX(51) and BANKEX(52), otherwise NSE_FNO
  let exchSeg = exchangeSegment;
  if (!exchSeg) {
    if (targetToken === '51' || targetToken === '52' || String(symbol).toUpperCase().includes('SENSEX') || String(symbol).toUpperCase().includes('BANKEX')) {
      exchSeg = 'BSE_FNO';
    } else {
      exchSeg = 'NSE_FNO';
    }
  }

  const requestBody = {
    exchangeSegment: exchSeg,
    interval: String(interval || '1').trim(),
    securityId: targetToken,
    instrument: 'OPTIDX',
    expiryFlag: String(expiryFlag || 'WEEK').toUpperCase(),
    expiryCode: String(expiryCode || '1'),
    strike: 'ATM',
    drvOptionType: String(drvOptionType || 'CALL').toUpperCase(),
    requiredData: [
      'start_Time',
      'timestamp',
      'open',
      'high',
      'low',
      'close',
      'iv',
      'volume',
      'strike',
      'oi',
      'spot'
    ],
    fromDate: String(startDateStr).split(' ')[0],
    toDate: String(endDateStr).split(' ')[0]
  };

  console.log(`[OptionCollector] Requesting DhanHQ /charts/rollingoption for ${symbol} (${requestBody.drvOptionType}, ExpiryCode: ${requestBody.expiryCode}, ${requestBody.fromDate} to ${requestBody.toDate})...`);

  const response = await dhanClient.post('/charts/rollingoption', requestBody);

  console.log("RAW RESPONSE");
  console.log(response.data.data?.ce?.volume?.slice(0, 20));
  console.log(response.data.data?.pe?.volume?.slice(0, 20));

  const responseData = response.data || {};
  const nestedData = responseData.data || responseData;

  // ── DEBUG: log response shape so we can diagnose empty-parse issues ───────
  const topKeys = Object.keys(responseData);
  const nestedKeys = (nestedData && typeof nestedData === 'object' && !Array.isArray(nestedData))
    ? Object.keys(nestedData)
    : (Array.isArray(nestedData) ? [`[array len=${nestedData.length}]`] : [String(nestedData)]);
  const ceLen = nestedData.ce ? (nestedData.ce.timestamp || nestedData.ce.open || []).length : 0;
  const peLen = nestedData.pe ? (nestedData.pe.timestamp || nestedData.pe.open || []).length : 0;
  console.log(
    `[OptionCollector][DEBUG] ${symbol} ${requestBody.drvOptionType} ${requestBody.fromDate}-${requestBody.toDate}` +
    ` | topKeys=[${topKeys.join(',')}] nestedKeys=[${nestedKeys.join(',')}]` +
    ` | ce.ts=${ceLen} pe.ts=${peLen}`
  );
  // ─────────────────────────────────────────────────────────────────────────

  const reqOptionType = String(requestBody.drvOptionType || 'CALL').toUpperCase();
  let targetObj = reqOptionType === 'CALL'
    ? (nestedData.ce || nestedData.CE)
    : (nestedData.pe || nestedData.PE);

  if (!targetObj || typeof targetObj !== 'object') {
    if (nestedData.timestamp || nestedData.open || nestedData.start_Time) {
      targetObj = nestedData;
    } else if (responseData.timestamp || responseData.open) {
      targetObj = responseData;
    } else {
      targetObj = {};
    }
  }

  const rawCandles = [];
  const symbolFormatted = String(symbol || 'NIFTY').trim().toUpperCase();

  // Check column-wise arrays in targetObj (ce or pe)
  const timeArr = targetObj.timestamp || targetObj.start_Time || targetObj.time || targetObj.date || [];
  const openArr = targetObj.open || [];
  const highArr = targetObj.high || [];
  const lowArr = targetObj.low || [];
  const closeArr = targetObj.close || [];
  const volArr = targetObj.volume || [];
  const oiArr = targetObj.oi || targetObj.openInterest || [];
  const spotArr = targetObj.spot || targetObj.underlyingClose || [];
  const ivArr = targetObj.iv || targetObj.impliedVolatility || [];
  const strikeArr = targetObj.strike || [];
  const expDateArr = targetObj.expiryDate || targetObj.expiry_date || [];

  if (Array.isArray(timeArr) && timeArr.length > 0) {
    for (let i = 0; i < timeArr.length; i++) {
      let ts = timeArr[i];
      let candleDate = typeof ts === 'number' ? (ts < 1e11 ? new Date(ts * 1000) : new Date(ts)) : new Date(ts);

      let expDateObj = null;
      if (Array.isArray(expDateArr) && expDateArr[i]) {
        expDateObj = new Date(expDateArr[i]);
      }

      rawCandles.push({
        instrument_token: targetToken,
        symbol: symbolFormatted,
        underlying: symbolFormatted,
        exchange: exchSeg,
        expiry_flag: requestBody.expiryFlag,
        expiry_code: parseInt(requestBody.expiryCode, 10),
        expiry_date: expDateObj ? expDateObj.toISOString().split('T')[0] : null,
        strike: !Number.isNaN(parseFloat(strikeArr[i])) ? parseFloat(strikeArr[i]) : null,
        option_type: reqOptionType,
        timestamp: candleDate,
        underlying_close: parseFloat(spotArr[i] || 0),
        open: parseFloat(openArr[i] || 0),
        high: parseFloat(highArr[i] || 0),
        low: parseFloat(lowArr[i] || 0),
        close: parseFloat(closeArr[i] || 0),
        // volume: parseInt(volArr[i] || 0, 10),
        volume: ((v) => {
          if (v < -2147483648) {
            console.warn(`Corrected Dhan volume overflow: ${v}`);
            return v + 4294967296;
          }
          if (v < 0) {
            console.warn(`Unexpected negative volume: ${v}`);
            return 0;
          }
          return v;
        })(parseInt(volArr[i] ?? 0, 10)),
        open_interest: parseInt(oiArr[i] || 0, 10),
        implied_volatility: parseFloat(ivArr[i] || 0)
      });
    }
  } else if (Array.isArray(targetObj)) {
    // Array of objects fallback
    for (const item of targetObj) {
      let candleDate = new Date(item.timestamp || item.start_Time || item.time || item[0]);
      let expDateObj = item.expiryDate || item.expiry_date ? new Date(item.expiryDate || item.expiry_date) : null;

      rawCandles.push({
        instrument_token: targetToken,
        symbol: symbolFormatted,
        underlying: symbolFormatted,
        exchange: exchSeg,
        expiry_flag: requestBody.expiryFlag,
        expiry_code: parseInt(requestBody.expiryCode, 10),
        expiry_date: expDateObj ? expDateObj.toISOString().split('T')[0] : null,
        strike: !Number.isNaN(parseFloat(item.strike)) ? parseFloat(item.strike) : null,
        option_type: reqOptionType,
        timestamp: candleDate,
        underlying_close: parseFloat(item.spot || item.underlying_close || 0),
        open: parseFloat(item.open || 0),
        high: parseFloat(item.high || 0),
        low: parseFloat(item.low || 0),
        close: parseFloat(item.close || 0),
        // volume: parseInt(item.volume || 0, 10),
        volume: (() => {
          let v = parseInt(item.volume ?? 0, 10);

          if (v < -2147483648) {
            console.warn(`Corrected Dhan volume overflow: ${v}`);
            return v + 4294967296;
          }

          if (v < 0) {
            console.warn(`Unexpected negative volume: ${v}`);
            return 0;
          }

          return v;
        })(),
        open_interest: parseInt(item.oi || item.open_interest || 0, 10),
        implied_volatility: parseFloat(item.iv || item.implied_volatility || 0)
      });
    }
  }

  // Sort chronologically by timestamp ascending explicitly
  rawCandles.sort((a, b) => new Date(a.timestamp) - new Date(b.timestamp));

  // ── Post-process each candle: expiry lookup + feature engineering ────────
  for (let i = 0; i < rawCandles.length; i++) {
    const current = rawCandles[i];

    // ── 1. Calendar-based expiry lookup
    const tradeDateStr = current.timestamp.toISOString().split('T')[0];
    const expiryInfo = getExpiryDetails({
      underlying: current.underlying || symbolFormatted,
      expiryFlag: current.expiry_flag || expiryFlag,
      expiryCode: current.expiry_code !== undefined ? current.expiry_code : expiryCode,
      tradeDate: tradeDateStr,
    });

    if (expiryInfo && expiryInfo.expiryDate) {
      current.expiry_date = expiryInfo.expiryDate;
      current.days_to_expiry = expiryInfo.daysToExpiry;
      current.days_to_expiry_percent = expiryInfo.daysToExpiryPercent;
      current.expiry_progress_percent = expiryInfo.expiryProgressPercent;
    } else {
      current.days_to_expiry = null;
      current.days_to_expiry_percent = null;
      current.expiry_progress_percent = null;
    }

    // ── 2. Feature Engineering (Single-Candle)
    current.atm_distance = current.strike !== null && current.underlying_close !== null
      ? current.strike - current.underlying_close
      : null;

    current.moneyness = current.underlying_close != null && current.underlying_close !== 0 && current.strike !== null
      ? (current.underlying_close - current.strike) / current.underlying_close
      : null;

    current.candle_range = current.high !== null && current.low !== null
      ? current.high - current.low
      : null;

    current.premium_return = current.open != null && current.open !== 0 && current.close !== null
      ? (current.close - current.open) / current.open
      : null;

    // ── 3. Feature Engineering (Cross-Candle)
    const contractKey = `${current.underlying}_${current.expiry_flag}_${current.expiry_code}_${current.option_type}_${current.strike}`;
    const prev = previousCandles.get(contractKey);

    if (prev) {
      const intervalMs = Number(interval) * 60 * 1000;
      const diffMs = current.timestamp.getTime() - new Date(prev.timestamp).getTime();
      const toleranceMs = 1000;
      const isConsecutive = Math.abs(diffMs - intervalMs) <= toleranceMs;

      if (isConsecutive) {
        // 4. Otherwise calculate spot_return
        // Protection against divide-by-zero
        if (prev.underlying_close == null || Number(prev.underlying_close) === 0) {
          current.spot_return = null;
        } else if (current.underlying_close != null) {
          current.spot_return = (current.underlying_close - Number(prev.underlying_close)) / Number(prev.underlying_close);
        } else {
          current.spot_return = null;
        }

        // oi_change_percent & change_in_oi
        current.change_in_oi = current.open_interest - (Number(prev.open_interest) || 0);

        if (prev.open_interest != null && Number(prev.open_interest) !== 0) {
          current.oi_change_percent = (current.change_in_oi / Number(prev.open_interest)) * 100;
        } else {
          current.oi_change_percent = null;
        }
      } else {
        current.spot_return = null;
        current.change_in_oi = null;
        current.oi_change_percent = null;
      }
    } else {
      current.change_in_oi = null;
      current.spot_return = null;
      current.oi_change_percent = null;
    }

    // ── 4. Update Map Cache with current full candle
    // Store a shallow copy to prevent reference mutation issues
    previousCandles.set(contractKey, { ...current });

    // Validation log for the first 10 candles
    if (i < 10 && process.env.NODE_ENV !== 'production') {
      const diffMs = prev ? current.timestamp.getTime() - new Date(prev.timestamp).getTime() : 'N/A';
      const isConsecutive = prev ? Math.abs(diffMs - (Number(interval) * 60 * 1000)) <= 1000 : 'N/A';
      console.log(`[Validation] Timestamp: ${current.timestamp.toISOString()} | Prev Timestamp: ${prev ? new Date(prev.timestamp).toISOString() : 'none'} | Diff(ms): ${diffMs} | IsConsecutive: ${isConsecutive} | Spot Return: ${current.spot_return} | OI Change: ${current.change_in_oi} | OI Chg %: ${current.oi_change_percent}`);
    }
  }

  return rawCandles;
};

module.exports = {
  generate30DayChunks,
  fetchSingleChunkOptionCandles,
  seedPreviousCandlesFromDB
};
