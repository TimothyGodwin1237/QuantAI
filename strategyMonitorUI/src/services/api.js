export const API_ORIGIN = import.meta.env.VITE_API_ORIGIN || `${window.location.protocol}//${window.location.hostname}:3002`;

export function socketUrl(mode) {
  const url = new URL(mode === 'ONLINE' ? '/ws/live' : '/ws/replay', API_ORIGIN);
  url.protocol = url.protocol === 'https:' ? 'wss:' : 'ws:';
  return url.toString();
}

async function get(path, options = {}) {
  const response = await fetch(`${API_ORIGIN}/api/${path}`, options);
  if (!response.ok) {
    const errorBody = await response.json().catch(() => ({}));
    throw new Error(errorBody.error || `API request failed: ${response.status}`);
  }
  return response.json();
}

export const fetchHealth = () => get('health');
export const fetchDateBounds = () => get('date-bounds');
export const fetchModels = () => get('models');
export const calculatePremiumTrade = (signal, settings, abortSignal) => get('premium-trade', {
  method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({signal,settings}), signal:abortSignal
});

/**
 * Fetch real historical option premium candles from raw_option_candles via API
 * @param {Object} params - { symbol, option_type, strike, timestamp, expiry_date }
 * @param {AbortSignal} [signal] - Optional abort signal for cancellation
 */
export const fetchOptionCandles = (params, signal) => {
  const filtered = Object.fromEntries(
    Object.entries(params).filter(([_, v]) => v !== undefined && v !== null && v !== '')
  );
  const query = new URLSearchParams(filtered).toString();
  return get(`option-candles?${query}`, { signal });
};
