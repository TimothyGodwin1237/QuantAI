export const API_ORIGIN = import.meta.env.VITE_API_ORIGIN || `${window.location.protocol}//${window.location.hostname}:3002`;
export function socketUrl(mode) {
  const url = new URL(mode === 'ONLINE' ? '/ws/live' : '/ws/replay', API_ORIGIN);
  url.protocol = url.protocol === 'https:' ? 'wss:' : 'ws:';
  return url.toString();
}
async function get(path) {
  const response = await fetch(`${API_ORIGIN}/api/${path}`);
  if (!response.ok) throw new Error(`API request failed: ${response.status}`);
  return response.json();
}
export const fetchHealth = () => get('health');
export const fetchDateBounds = () => get('date-bounds');
export const fetchModels = () => get('models');
