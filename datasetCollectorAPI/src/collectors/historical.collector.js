const { getDhanClient } = require('../config/dhan');

/**
 * Generate 90-day (maximum allowed by DhanHQ) consecutive date chunks between fromdate and todate
 * @param {string} fromdateStr - "YYYY-MM-DD" or "YYYY-MM-DD HH:MM"
 * @param {string} todateStr - "YYYY-MM-DD" or "YYYY-MM-DD HH:MM"
 * @returns {Array<{ fromDate: string, toDate: string, label: string }>} Array of <= 90 day sub-ranges
 */
const generate90DayChunks = (fromdateStr, todateStr) => {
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
  const maxChunkDays = 89; // 90 days inclusive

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
 * Normalize interval string from UI / SmartAPI formats to DhanHQ format
 */
const mapIntervalToDhan = (interval) => {
  if (!interval) return '1';
  const upper = String(interval).toUpperCase().trim();
  if (upper === 'ONE_MINUTE' || upper === '1MIN' || upper === '1M' || upper === '1') return '1';
  if (upper === 'FIVE_MINUTE' || upper === '5MIN' || upper === '5M' || upper === '5') return '5';
  if (upper === 'FIFTEEN_MINUTE' || upper === '15MIN' || upper === '15M' || upper === '15') return '15';
  if (upper === 'THIRTY_MINUTE' || upper === '30MIN' || upper === '30M' || upper === '30') return '30';
  if (upper === 'ONE_HOUR' || upper === '60MIN' || upper === '60M' || upper === '60') return '60';
  if (upper === 'ONE_DAY' || upper === 'DAY' || upper === 'D' || upper === 'DAILY') return 'D';
  return '1';
};

/**
 * Fetch historical candles for a single date range chunk (<= 90 days) from DhanHQ API v2
 */
const fetchSingleChunkCandles = async ({
  exchange = 'NSE_EQ',
  symbol,
  token,
  symboltoken,
  securityId,
  interval = 'ONE_MINUTE',
  fromDate,
  toDate,
  fromdate,
  todate,
  instrumenttype,
  instrument
}) => {
  const targetToken = securityId || token || symboltoken;
  if (!targetToken) {
    throw new Error('securityId / token is required to fetch historical candles from DhanHQ API.');
  }

  const startDateStr = fromDate || fromdate;
  const endDateStr = toDate || todate;

  if (!startDateStr || !endDateStr) {
    throw new Error('fromDate and toDate are required to fetch historical candles.');
  }

  const dhanClient = await getDhanClient();
  const dhanInterval = mapIntervalToDhan(interval);
  const isDaily = dhanInterval === 'D';

  const endpoint = isDaily ? '/charts/historical' : '/charts/intraday';

  const symUpper = String(symbol || '').trim().toUpperCase();
  const instUpper = String(instrument || instrumenttype || '').trim().toUpperCase();
  let exchangeSegment = String(exchange || 'NSE_EQ').trim().toUpperCase();

  const isIndex = instUpper === 'INDEX' || 
                  exchangeSegment === 'IDX_I' || 
                  exchangeSegment === 'IDX' || 
                  ['BANKNIFTY', 'NIFTY', 'FINNIFTY', 'MIDCPNIFTY', 'SENSEX', 'BANKEX', 'NIFTY BANK', 'NIFTY 50'].includes(symUpper);

  if (isIndex) {
    exchangeSegment = 'IDX_I';
  } else {
    if (exchangeSegment === 'NSE') exchangeSegment = 'NSE_EQ';
    if (exchangeSegment === 'BSE') exchangeSegment = 'BSE_EQ';
    if (exchangeSegment === 'MCX') exchangeSegment = 'MCX_COMM';
  }

  const requestBody = {
    securityId: String(targetToken).trim(),
    exchangeSegment: exchangeSegment,
    instrument: isIndex ? 'INDEX' : (instUpper || 'EQUITY'),
    fromDate: String(startDateStr).split(' ')[0],
    toDate: String(endDateStr).split(' ')[0]
  };

  if (!isDaily) {
    requestBody.interval = dhanInterval;
  }

  console.log(`[HistoricalCollector] Requesting DhanHQ API (${dhanInterval}) for ${symbol || targetToken} (${requestBody.fromDate} to ${requestBody.toDate}) [Seg: ${exchangeSegment}, Inst: ${requestBody.instrument}]...`);

  const response = await dhanClient.post(endpoint, requestBody);
  const data = response.data || {};

  const candles = [];
  const formattedSymbol = symbol || targetToken;

  // Dhan returns column arrays: timestamp, open, high, low, close, volume
  if (data.timestamp && Array.isArray(data.timestamp)) {
    for (let i = 0; i < data.timestamp.length; i++) {
      let ts = data.timestamp[i];
      // Convert epoch timestamp to Date (handle seconds vs milliseconds)
      let candleDate = typeof ts === 'number' ? (ts < 1e11 ? new Date(ts * 1000) : new Date(ts)) : new Date(ts);

      candles.push({
        symbol: formattedSymbol,
        token: String(targetToken).trim(),
        interval: interval || 'ONE_MINUTE',
        timestamp: candleDate,
        open: parseFloat(data.open[i] || 0),
        high: parseFloat(data.high[i] || 0),
        low: parseFloat(data.low[i] || 0),
        close: parseFloat(data.close[i] || 0),
        volume: parseInt(data.volume[i] || 0, 10)
      });
    }
  } else if (Array.isArray(data)) {
    // Handling array of objects if returned
    for (const item of data) {
      candles.push({
        symbol: formattedSymbol,
        token: String(targetToken).trim(),
        interval: interval || 'ONE_MINUTE',
        timestamp: new Date(item.timestamp || item[0]),
        open: parseFloat(item.open || item[1] || 0),
        high: parseFloat(item.high || item[2] || 0),
        low: parseFloat(item.low || item[3] || 0),
        close: parseFloat(item.close || item[4] || 0),
        volume: parseInt(item.volume || item[5] || 0, 10)
      });
    }
  }

  return candles;
};

const fetchCandles = async (params) => {
  return await fetchSingleChunkCandles(params);
};

module.exports = {
  fetchCandles,
  fetchSingleChunkCandles,
  generate90DayChunks,
  mapIntervalToDhan
};
