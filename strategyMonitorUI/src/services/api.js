const API_BASE = 'http://localhost:3002/api';

/**
 * Fetch historical candles and generated AI signals for a date range
 */
export async function fetchHistoricalCandles({
  fromDate,
  toDate,
  symbol = 'NIFTY',
  limit = 15000,
  signalsOnly = false,
}) {
  const params = new URLSearchParams({
    from_date: fromDate,
    to_date: toDate,
    symbol,
    limit: String(limit),
  });

  if (signalsOnly) {
    params.append('signals_only', 'true');
  }

  const response = await fetch(`${API_BASE}/historical-candles?${params.toString()}`);
  if (!response.ok) {
    const errorBody = await response.json().catch(() => ({}));
    throw new Error(errorBody.message || errorBody.error || `HTTP ${response.status}`);
  }
  return response.json();
}

/**
 * Fetch available date boundaries and suggested testing presets
 */
export async function fetchDateBounds() {
  const response = await fetch(`${API_BASE}/date-bounds`);
  if (!response.ok) {
    throw new Error(`HTTP ${response.status}`);
  }
  return response.json();
}

/**
 * Health check on backend bridge API and database
 */
export async function fetchHealth() {
  const response = await fetch(`${API_BASE}/health`);
  if (!response.ok) {
    throw new Error(`HTTP ${response.status}`);
  }
  return response.json();
}
