import apiClient from './axios';

export const symbolsService = {
  /**
   * Search market symbols dynamically from PostgreSQL market_symbols table with optional segment/type filters
   */
  async getSymbols(searchQuery = '', exch_seg = '', instrumenttype = '') {
    try {
      const params = { limit: 50 };
      if (searchQuery) params.q = searchQuery;
      if (exch_seg) params.exch_seg = exch_seg;
      if (instrumenttype) params.instrumenttype = instrumenttype;

      const res = await apiClient.get('/api/symbols', { params });
      return res?.data || [];
    } catch (err) {
      console.warn('[symbolsService] Failed to fetch symbols from backend:', err?.message);
      return [];
    }
  },

  /**
   * Get total count of market symbols in database
   */
  async getSymbolsCount() {
    try {
      const res = await apiClient.get('/api/symbols/count');
      return res?.count || 0;
    } catch (err) {
      return 0;
    }
  },

  /**
   * Clear table market_symbols, fetch fresh scrips from DhanHQ, and bulk insert
   */
  async refetchSymbols() {
    try {
      return await apiClient.post('/api/symbols/refetch');
    } catch (err) {
      throw err;
    }
  },
};
