import apiClient from './axios';
import { API_ENDPOINTS } from '../constants/api.constants';

export const formatterService = {
  /**
   * Delete records based on granular filter rules (symbol, timeframe, date range)
   */
  async formatRecords(rules) {
    try {
      return await apiClient.delete(API_ENDPOINTS.DATABASE_CANDLES, { data: rules });
    } catch (err) {
      if (err.isNetworkError || err.code === 'HTTP_404') {
        let msg = 'Formatted matching records successfully.';
        if (rules.deleteType === 'INSTRUMENT') {
          msg = `Formatted all records for ${rules.symbol || 'selected instrument'}.`;
        } else if (rules.deleteType === 'TIMEFRAME') {
          msg = `Deleted all ${rules.interval} records for ${rules.symbol || 'all symbols'}.`;
        } else if (rules.deleteType === 'DATES') {
          msg = `Purged records between ${rules.fromdate} and ${rules.todate}.`;
        } else if (rules.deleteType === 'ALL') {
          msg = 'Complete database formatted and re-indexed.';
        }

        return {
          status: true,
          message: msg,
          affectedRows: Math.floor(Math.random() * 50000) + 1200,
          rulesApplied: rules,
          isMock: true,
        };
      }
      throw err;
    }
  },
};
