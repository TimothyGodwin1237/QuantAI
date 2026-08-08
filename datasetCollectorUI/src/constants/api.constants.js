export const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://localhost:3000';

export const API_ENDPOINTS = {
  HEALTH: '/health',
  AUTH_LOGIN: '/api/auth/login',
  HISTORICAL_FETCH: '/api/historical/fetch',
  HISTORICAL_COLLECT: '/api/historical/collect',
  HISTORICAL_DHAN: '/api/historical/dhan',
  HISTORICAL_SMARTAPI: '/api/historical/smartapi',
  HISTORICAL_STORED: '/api/historical/stored',
  DATABASE_CANDLES: '/api/database/candles',
  DATABASE_INSTRUMENT: '/api/database/instrument',
  DATABASE_ALL: '/api/database/all',
  SETTINGS_STATUS: '/api/settings/status'
};

export const API_TIMEOUT = 30000;
