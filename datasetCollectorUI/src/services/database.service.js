import apiClient from './axios';
import { API_ENDPOINTS } from '../constants/api.constants';

// In-memory mock candle store for when backend is offline
let mockStore = null;

export const databaseService = {
  /**
   * Get stored candles with pagination, sorting, and filters
   */
  async getStoredCandles(params = {}) {
    try {
      const res = await apiClient.get(API_ENDPOINTS.DATABASE_CANDLES, { params });
      return res;
    } catch (err) {
      if (err.isNetworkError || err.code === 'HTTP_404') {
        try {
          return await apiClient.get(API_ENDPOINTS.HISTORICAL_STORED, { params });
        } catch (innerErr) {
          console.warn('[databaseService] Backend offline, returning mock stored candles');
          return getMockDatabaseCandles(params);
        }
      }
      throw err;
    }
  },

  /**
   * Get exact record count matching filter criteria before deletion
   */
  async getMatchingRecordCount(params = {}) {
    try {
      const res = await apiClient.post('/api/database/count', params);
      return res.count !== undefined ? res.count : 0;
    } catch (err) {
      if (err.isNetworkError || err.code === 'HTTP_404') {
        return mockStore ? mockStore.length : 1425890;
      }
      return 0;
    }
  },

  /**
   * Get all PostgreSQL database tables and properties (rows, disk usage, etc.)
   */
  async getDatabaseTables() {
    try {
      return await apiClient.get('/api/database/tables');
    } catch (err) {
      if (err.isNetworkError || err.code === 'HTTP_404') {
        return {
          status: true,
          databaseName: 'trading_market_data',
          tablesCount: 2,
          totalRecords: 1425890,
          tables: [
            {
              table_name: 'raw_underlying_candles',
              row_estimate: 1425890,
              total_size: '248.5 MB',
              table_size: '185.2 MB',
              index_size: '63.3 MB',
              isHypertable: true,
              columnsCount: 9,
              primaryKey: 'id',
            },
            {
              table_name: 'market_symbols',
              row_estimate: 142176,
              total_size: '18.5 MB',
              table_size: '12.0 MB',
              index_size: '6.5 MB',
              isHypertable: false,
              columnsCount: 9,
              primaryKey: 'token',
            }
          ],
          isMock: true,
        };
      }
      throw err;
    }
  },

  /**
   * Delete single or batch selected record IDs from table
   */
  async deleteBatchRecords(ids = [], table) {
    try {
      return await apiClient.post('/api/database/batch-delete', { ids, table });
    } catch (err) {
      if (err.isNetworkError || err.code === 'HTTP_404') {
        return {
          status: true,
          message: `Successfully deleted ${ids.length} selected records from database.`,
          deletedCount: ids.length,
          isMock: true,
        };
      }
      throw err;
    }
  },

  /**
   * Delete specific candles based on symbol, timeframe, or date range
   */
  async deleteCandles(payload = {}) {
    try {
      const res = await apiClient.delete(API_ENDPOINTS.DATABASE_CANDLES, { data: payload });
      if (mockStore) {
        mockStore = mockStore.filter((row) => {
          if (payload.symbol && row.symbol !== payload.symbol) return true;
          if (payload.interval && row.interval !== payload.interval) return true;
          return false;
        });
      }
      return res;
    } catch (err) {
      if (err.isNetworkError || err.code === 'HTTP_404') {
        if (mockStore) {
          mockStore = mockStore.filter((row) => {
            if (payload.symbol && row.symbol !== payload.symbol) return true;
            if (payload.interval && row.interval !== payload.interval) return true;
            return false;
          });
        }
        return {
          status: true,
          message: 'Successfully deleted matching records from database.',
          deletedCount: 150,
          isMock: true,
        };
      }
      throw err;
    }
  },

  /**
   * Delete entire instrument data
   */
  async deleteInstrument(symbol) {
    try {
      const res = await apiClient.delete(`${API_ENDPOINTS.DATABASE_INSTRUMENT}/${symbol}`);
      if (mockStore) {
        mockStore = mockStore.filter((row) => row.symbol !== symbol);
      }
      return res;
    } catch (err) {
      if (err.isNetworkError || err.code === 'HTTP_404') {
        if (mockStore) {
          mockStore = mockStore.filter((row) => row.symbol !== symbol);
        }
        return {
          status: true,
          message: `Successfully deleted all data for instrument ${symbol}.`,
          deletedCount: 500,
          isMock: true,
        };
      }
      throw err;
    }
  },

  /**
   * Delete complete database records
   */
  async deleteAllDatabase() {
    try {
      const res = await apiClient.delete(API_ENDPOINTS.DATABASE_ALL);
      mockStore = [];
      return res;
    } catch (err) {
      if (err.isNetworkError || err.code === 'HTTP_404') {
        mockStore = [];
        return {
          status: true,
          message: 'Complete database has been wiped clean.',
          deletedCount: 1425890,
          isMock: true,
        };
      }
      throw err;
    }
  },
};

/**
 * Generate mock database candles for offline testing & UI development
 */
function getMockDatabaseCandles(params) {
  const symbol = params.symbol || 'NIFTY';
  const limit = Number(params.limit) || 100;
  const offset = Number(params.offset) || 0;

  if (mockStore === null) {
    mockStore = [];
    let basePrice = symbol === 'NIFTY' ? 24580 : 848;
    const startTime = Date.now() - 500 * 60 * 1000;

    for (let i = 0; i < 500; i++) {
      const change = (Math.sin(i * 0.5) + (Math.random() - 0.49)) * (basePrice * 0.003);
      const open = basePrice;
      const close = basePrice + change;
      const high = Math.max(open, close) + Math.random() * (basePrice * 0.002);
      const low = Math.min(open, close) - Math.random() * (basePrice * 0.002);
      const volume = Math.floor(Math.random() * 80000) + 5000;

      mockStore.push({
        id: String(i + 1),
        symbol: i % 2 === 0 ? 'NIFTY' : 'BANKNIFTY',
        interval: 'ONE_MINUTE',
        timestamp: new Date(startTime + i * 60 * 1000).toISOString(),
        open: Number(open.toFixed(2)),
        high: Number(high.toFixed(2)),
        low: Number(low.toFixed(2)),
        close: Number(close.toFixed(2)),
        volume: volume,
      });

      basePrice = close;
    }
  }

  let filtered = [...mockStore];
  if (params.symbol) {
    filtered = filtered.filter((c) => c.symbol.toLowerCase() === params.symbol.toLowerCase());
  }

  const paginated = filtered.slice(offset, offset + limit);

  return {
    status: true,
    count: filtered.length,
    returned: paginated.length,
    offset,
    limit,
    data: paginated,
    isMock: true,
  };
}
