const axios = require('axios');
const { Op } = require('sequelize');
const MarketSymbol = require('../models/marketSymbols.model');
const { getDhanClient } = require('../config/dhan');

const DHAN_SCRIP_MASTER_URL = 'https://images.dhan.co/api-data/api-scrip-master.csv';

/**
 * Standard DhanHQ Security IDs for Major Indian Market Indices
 */
const GUARANTEED_MAJOR_INDICES = [
  { token: '13', symbol: 'NIFTY', name: 'Nifty 50 Index', exch_seg: 'IDX_I', instrumenttype: 'INDEX', lotsize: '1' },
  { token: '25', symbol: 'BANKNIFTY', name: 'Nifty Bank Index', exch_seg: 'IDX_I', instrumenttype: 'INDEX', lotsize: '1' },
  { token: '27', symbol: 'FINNIFTY', name: 'Nifty Financial Services', exch_seg: 'IDX_I', instrumenttype: 'INDEX', lotsize: '1' },
  { token: '28', symbol: 'MIDCPNIFTY', name: 'Nifty Midcap Select', exch_seg: 'IDX_I', instrumenttype: 'INDEX', lotsize: '1' },
  { token: '51', symbol: 'SENSEX', name: 'S&P BSE SENSEX', exch_seg: 'IDX_I', instrumenttype: 'INDEX', lotsize: '1' },
  { token: '52', symbol: 'BANKEX', name: 'S&P BSE BANKEX', exch_seg: 'IDX_I', instrumenttype: 'INDEX', lotsize: '1' }
];

/**
 * Robust CSV parser handling quotes, comma separation, and clean headers
 */
const parseCSV = (csvText) => {
  const lines = csvText.split(/\r?\n/).filter(line => line.trim().length > 0);
  if (lines.length === 0) return [];

  const parseLine = (line) => {
    const result = [];
    let start = 0;
    let inQuotes = false;
    for (let i = 0; i < line.length; i++) {
      if (line[i] === '"') {
        inQuotes = !inQuotes;
      } else if (line[i] === ',' && !inQuotes) {
        let field = line.substring(start, i).trim();
        if (field.startsWith('"') && field.endsWith('"')) {
          field = field.slice(1, -1).replace(/""/g, '"');
        }
        result.push(field);
        start = i + 1;
      }
    }
    let lastField = line.substring(start).trim();
    if (lastField.startsWith('"') && lastField.endsWith('"')) {
      lastField = lastField.slice(1, -1).replace(/""/g, '"');
    }
    result.push(lastField);
    return result;
  };

  const rawHeaderLine = lines[0].replace(/^\uFEFF/, '');
  const headers = parseLine(rawHeaderLine).map(h => h.trim().toUpperCase());
  const records = [];

  for (let i = 1; i < lines.length; i++) {
    const row = parseLine(lines[i]);
    if (row.length === headers.length) {
      const obj = {};
      headers.forEach((header, index) => {
        obj[header] = row[index];
      });
      records.push(obj);
    }
  }

  return records;
};

/**
 * Helper to determine if an instrument is an Option or Future contract (to exclude them)
 */
const isDerivativeContract = (item) => {
  const optionType = (item.SEM_OPTION_TYPE || item.optionType || '').trim().toUpperCase();
  const instType = (item.SEM_EXCH_INSTRUMENT_TYPE || item.SEM_INSTRUMENT_NAME || item.instrumentType || '').trim().toUpperCase();
  const series = (item.SEM_SERIES || item.series || '').trim().toUpperCase();
  const symbol = (item.SEM_TRADING_SYMBOL || item.tradingSymbol || item.symbol || '').trim().toUpperCase();
  const segment = (item.SEM_SEGMENT || item.segment || '').trim().toUpperCase();

  // Exclude Options (CE / PE)
  if (optionType === 'CE' || optionType === 'PE') return true;

  // Exclude Futures (FUTCUR, FUTIDX, FUTSTK, FUTO, etc) & Options (OPTCUR, OPTIDX, OPTSTK)
  if (instType.startsWith('FUT') || instType.startsWith('OPT')) return true;

  // Exclude Trading Symbols ending with CE, PE, FUT, or containing F&O dates
  if (/-CE$|-PE$|-FUT$/i.test(symbol) || /\b(JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)\b.*(CE|PE|FUT)/i.test(symbol)) {
    return true;
  }

  // Exclude F&O segments or series
  if (series === 'FO' || series === 'SO' || segment === 'D' || segment === 'C' || segment === 'M') {
    return true;
  }

  return false;
};

/**
 * Helper to check if symbol is a major Indian market index
 */
const isMajorIndex = (symbol, name, instType, segment) => {
  const s = String(symbol || '').toUpperCase().trim();
  const n = String(name || '').toUpperCase().trim();
  const t = String(instType || '').toUpperCase().trim();
  const seg = String(segment || '').toUpperCase().trim();

  if (seg === 'I' || seg === 'IDX_I' || seg === 'IDX' || t.includes('INDEX') || t.includes('IDX')) return true;
  if (/NIFTY|BANKNIFTY|FINNIFTY|MIDCPNIFTY|SENSEX|BANKEX/i.test(s) || /NIFTY|BANK|SENSEX/i.test(n)) return true;
  return false;
};

/**
 * Fetch fresh trading scrips (Stocks & Indices ONLY) and persist to market_symbols table
 */
const refetchMarketSymbols = async () => {
  console.log('[DhanSymbols] Downloading Instrument Master');
  let rawScrips = [];

  // Attempt 1: Call official DhanHQ REST API GET /v2/instrument/{exchangeSegment} for Stocks & Indices
  try {
    const dhanClient = await getDhanClient();
    const segments = ['NSE_EQ', 'IDX_I', 'BSE_EQ'];
    console.log(`[SymbolsService] Fetching Index and Stocks via DhanHQ API endpoints (${segments.join(', ')})...`);

    for (const seg of segments) {
      try {
        const apiRes = await dhanClient.get(`/instrument/${seg}`);
        if (apiRes.data && Array.isArray(apiRes.data)) {
          console.log(`[SymbolsService] Received ${apiRes.data.length.toLocaleString()} items from /instrument/${seg}`);
          rawScrips.push(...apiRes.data);
        }
      } catch (segErr) {
        console.warn(`[SymbolsService] /instrument/${seg} notice:`, segErr.message);
      }
    }
  } catch (apiErr) {
    console.warn('[SymbolsService] Direct API /instrument fetch failed, using Scrip Master CSV fallback with strict filtering:', apiErr.message);
  }

  // Attempt 2: Fallback to Scrip Master CSV if API did not return items
  if (rawScrips.length === 0) {
    console.log(`[SymbolsService] Downloading Dhan Scrip Master CSV from ${DHAN_SCRIP_MASTER_URL}...`);
    const response = await axios.get(DHAN_SCRIP_MASTER_URL, {
      headers: {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)',
        'Accept': 'text/csv, text/plain, */*'
      },
      timeout: 120000,
      responseType: 'text'
    });

    if (!response || !response.data) {
      throw new Error('Failed to fetch Dhan Scrip Master CSV or received empty response.');
    }

    rawScrips = parseCSV(response.data);
    console.log(`[SymbolsService] Parsed ${rawScrips.length.toLocaleString()} total raw scrips from Dhan Scrip Master.`);
  }

  // Filter valid scrip objects keeping STOCKS and INDICES ONLY (strictly excluding CE, PE, FUT contracts)
  const validSymbolsMap = new Map();
  let derivativeCount = 0;

  // Pre-seed guaranteed major indices (NIFTY, BANKNIFTY, FINNIFTY, MIDCPNIFTY, SENSEX, BANKEX)
  GUARANTEED_MAJOR_INDICES.forEach(idx => {
    validSymbolsMap.set(`${idx.exch_seg}_${idx.token}`, idx);
  });

  rawScrips.forEach(item => {
    // Skip all derivative contracts (Options CE/PE, Futures FUT)
    if (isDerivativeContract(item)) {
      derivativeCount++;
      return;
    }

    const securityId = item.SEM_SMST_SECURITY_ID || item.SEM_SM_SECURITY_ID || item.SECURITY_ID || item.SEM_SECURITY_ID || item.securityId || item.SCRIP_CODE || item.TOKEN;
    const tradingSymbol = item.SEM_TRADING_SYMBOL || item.SM_SYMBOL_NAME || item.SEM_CUSTOM_SYMBOL || item.tradingSymbol || item.symbol || item.SEM_INSTRUMENT_NAME;

    if (securityId && tradingSymbol) {
      const tokenStr = String(securityId).trim();
      const instType = (item.SEM_EXCH_INSTRUMENT_TYPE || item.SEM_INSTRUMENT_NAME || item.instrumentType || 'EQUITY').trim().toUpperCase();
      const exchange = (item.SEM_EXM_EXCH_ID || item.exchangeSegment || item.EXCHANGE || 'NSE').trim();
      const segment = (item.SEM_SEGMENT || item.segment || '').trim().toUpperCase();
      const cleanSymbol = String(tradingSymbol).trim();
      const cleanName = String(item.SEM_CUSTOM_SYMBOL || item.SM_SYMBOL_NAME || item.displayName || cleanSymbol).trim();

      const isIdx = isMajorIndex(cleanSymbol, cleanName, instType, segment);
      const exchSeg = isIdx ? 'IDX_I' : exchange.includes('BSE') ? 'BSE_EQ' : 'NSE_EQ';
      const mapKey = `${exchSeg}_${tokenStr}`;

      if (tokenStr && !validSymbolsMap.has(mapKey)) {
        validSymbolsMap.set(mapKey, {
          token: tokenStr,
          symbol: cleanSymbol,
          name: cleanName,
          expiry: null,
          strike: null,
          lotsize: (item.SEM_LOT_UNITS || item.lotSize || '1')?.trim() || '1',
          instrumenttype: isIdx ? 'INDEX' : 'EQUITY',
          exch_seg: exchSeg,
          tick_size: (item.SEM_TICK_SIZE || item.tickSize || null)?.trim() || null
        });

        // Add user-friendly aliases for Nifty Bank, Nifty 50, Finnifty
        if (cleanSymbol === 'NIFTY BANK' || cleanName.toUpperCase() === 'NIFTY BANK') {
          validSymbolsMap.set('IDX_I_ALIAS_BANKNIFTY', {
            token: tokenStr,
            symbol: 'BANKNIFTY',
            name: 'Nifty Bank Index',
            expiry: null,
            strike: null,
            lotsize: '1',
            instrumenttype: 'INDEX',
            exch_seg: 'IDX_I',
            tick_size: null
          });
        } else if (cleanSymbol === 'NIFTY 50' || cleanName.toUpperCase() === 'NIFTY 50') {
          validSymbolsMap.set('IDX_I_ALIAS_NIFTY', {
            token: tokenStr,
            symbol: 'NIFTY',
            name: 'Nifty 50 Index',
            expiry: null,
            strike: null,
            lotsize: '1',
            instrumenttype: 'INDEX',
            exch_seg: 'IDX_I',
            tick_size: null
          });
        }
      }
    }
  });

  const formattedRecords = Array.from(validSymbolsMap.values());
  console.log(`[SymbolsService] Filtered out ${derivativeCount.toLocaleString()} options/futures contracts.`);
  console.log(`[SymbolsService] Prepared ${formattedRecords.length.toLocaleString()} Index & Stock symbols ONLY. Syncing table market_symbols...`);

  // Sync / rebuild market_symbols table schema if needed
  await MarketSymbol.sync({ force: true });

  // Bulk insert in chunks of 5000 records
  const chunkSize = 5000;
  let insertedTotal = 0;

  for (let i = 0; i < formattedRecords.length; i += chunkSize) {
    const chunk = formattedRecords.slice(i, i + chunkSize);
    await MarketSymbol.bulkCreate(chunk, { ignoreDuplicates: true, logging: false });
    insertedTotal += chunk.length;
    console.log(`[SymbolsService] Inserted ${insertedTotal.toLocaleString()} / ${formattedRecords.length.toLocaleString()} Index & Stock symbols into PostgreSQL DB.`);
  }

  console.log('[DhanSymbols] Instrument Master Updated');
  console.log(`[SymbolsService] Sync complete! Total Index & Stock symbols stored: ${insertedTotal.toLocaleString()}.`);
  return {
    totalScrips: rawScrips.length,
    filteredOutDerivatives: derivativeCount,
    insertedCount: insertedTotal
  };
};

/**
 * Query stored market symbols with multi-term flexible search (handles 'bank nifty', 'banknifty', 'nifty bank', etc.)
 */
const getStoredSymbols = async ({ search, exch_seg, instrumenttype, type, limit = 50, offset = 0 }) => {
  const whereClause = {};

  const targetType = (instrumenttype || type || '').trim().toUpperCase();
  const targetSeg = (exch_seg || '').trim().toUpperCase();

  if (targetType === 'INDEX' || targetType === 'INDICES') {
    whereClause.instrumenttype = 'INDEX';
  } else if (targetType === 'EQUITY' || targetType === 'STOCK' || targetType === 'STOCKS') {
    whereClause.instrumenttype = 'EQUITY';
  }

  if (targetSeg) {
    if (targetSeg === 'IDX' || targetSeg === 'IDX_I' || targetSeg === 'INDEX') {
      whereClause[Op.or] = [
        { exch_seg: { [Op.iLike]: '%IDX%' } },
        { instrumenttype: { [Op.iLike]: '%INDEX%' } }
      ];
    } else if (targetSeg === 'NSE' || targetSeg === 'NSE_EQ') {
      whereClause.exch_seg = { [Op.iLike]: '%NSE%' };
    } else if (targetSeg === 'BSE' || targetSeg === 'BSE_EQ') {
      whereClause.exch_seg = { [Op.iLike]: '%BSE%' };
    } else {
      whereClause.exch_seg = targetSeg;
    }
  }

  if (search && String(search).trim() !== '') {
    const q = String(search).trim();
    // Normalize query to match spaces, hyphens, or concatenated words e.g. "bank nifty" -> "bank%nifty"
    const words = q.split(/[\s\-_]+/).filter(w => w.length > 0);
    const flexiblePattern = `%${words.join('%')}%`;
    const noSpacePattern = `%${q.replace(/\s+/g, '')}%`;

    whereClause[Op.or] = [
      { symbol: { [Op.iLike]: `${q}%` } },
      { symbol: { [Op.iLike]: flexiblePattern } },
      { symbol: { [Op.iLike]: noSpacePattern } },
      { name: { [Op.iLike]: `${q}%` } },
      { name: { [Op.iLike]: flexiblePattern } },
      { name: { [Op.iLike]: noSpacePattern } },
      { token: { [Op.iLike]: `${q}%` } },
      { token: { [Op.iLike]: `%${q}%` } }
    ];
  }

  const searchEscaped = (search || '').replace(/'/g, "''");

  const { count, rows } = await MarketSymbol.findAndCountAll({
    where: whereClause,
    order: [
      [
        MarketSymbol.sequelize.literal(`
          CASE 
            WHEN symbol ILIKE 'BANKNIFTY' OR symbol ILIKE 'NIFTY BANK' THEN 0
            WHEN symbol ILIKE 'NIFTY' OR symbol ILIKE 'NIFTY 50' THEN 1
            WHEN symbol ILIKE 'FINNIFTY' OR symbol ILIKE 'NIFTY FIN%' THEN 2
            WHEN symbol ILIKE 'MIDCPNIFTY' THEN 3
            WHEN symbol ILIKE 'SENSEX' THEN 4
            WHEN symbol ILIKE '${searchEscaped}' THEN 5
            WHEN symbol ILIKE 'BANKNIFTY%' OR symbol ILIKE 'NIFTY BANK%' THEN 6
            WHEN symbol ILIKE 'NIFTY%' THEN 7
            WHEN instrumenttype ILIKE 'INDEX' THEN 8
            ELSE 9 
          END`), 'ASC'
      ],
      ['symbol', 'ASC']
    ],
    limit: parseInt(limit, 10),
    offset: parseInt(offset, 10)
  });

  return { count, rows };
};

/**
 * Get total count of market symbols
 */
const getSymbolsCount = async () => {
  return await MarketSymbol.count();
};

module.exports = {
  refetchMarketSymbols,
  getStoredSymbols,
  getSymbolsCount
};
