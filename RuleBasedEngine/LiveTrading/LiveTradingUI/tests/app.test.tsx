import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import App from '../src/App';

vi.mock('../src/Chart', () => ({ default: () => <div>Market chart</div> }));
let socket: FakeSocket;
class FakeSocket {
  onopen?: () => void;
  onmessage?: (event: { data: string }) => void;
  onclose?: () => void;
  onerror?: () => void;
  constructor() { socket = this; }
  close() {}
  sendEvent(type: string, data: unknown) { this.onmessage?.({ data: JSON.stringify({ type, data }) }); }
}
const signal = (id: number, side: string) => ({ id, side, status: 'REJECTED', as_of: '2026-11-16T04:30:00Z', data: { price: 26150, signal: side, readiness: { rejected: ['SPREAD_LIMIT'] } } });

beforeEach(() => {
  vi.stubGlobal('WebSocket', FakeSocket);
  vi.stubGlobal('fetch', vi.fn(async (url: string) => ({ ok: true, json: async () => url.endsWith('/settings') ? { target_rupees: 10, stop_rupees: 5, max_strike_distance_points: 100 } : url.endsWith('/start') ? { enabled: true, state: 'monitoring' } : [] })));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

test('paper mode, websocket snapshot and directional ledger are real-data driven', async () => {
  render(<App/>);
  socket.sendEvent('snapshot', { status: { state: 'idle', balance: 50000, last_decision: { signal: 'NO TRADE', reasons: ['WAIT'] } }, candles: [], signals: [signal(1, 'CALL'), signal(2, 'PUT')], trades: [] });
  expect(await screen.findByText('NO TRADE')).toBeInTheDocument();
  expect(screen.getByText('PAPER ONLY')).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Signals' }));
  expect(await screen.findByRole('cell', { name: 'CALL' })).toBeInTheDocument();
  expect(screen.getByRole('cell', { name: 'PUT' })).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText('Signal side'), { target: { value: 'CALL' } });
  expect(screen.queryByRole('cell', { name: 'PUT' })).not.toBeInTheDocument();
  expect(screen.getByText('SPREAD_LIMIT')).toBeInTheDocument();
});

test('start uses local paper endpoint and settings clearly apply next session', async () => {
  render(<App/>);
  fireEvent.click(screen.getByRole('button', { name: 'Start paper engine' }));
  await waitFor(() => expect(fetch).toHaveBeenCalledWith('/api/start', expect.objectContaining({ method: 'POST' })));
  fireEvent.click(screen.getByRole('button', { name: 'Settings' }));
  expect(await screen.findByLabelText('target_rupees')).toHaveValue(10);
  expect(screen.getByText('Saved changes apply to the next new session')).toBeInTheDocument();
  expect((fetch as any).mock.calls.some(([url]: [string]) => url.includes('dhan.co') || url.includes('/orders'))).toBe(false);
});

test('near-ATM distance is editable in points, with effective legacy-session value shown', async () => {
  render(<App/>);
  socket.sendEvent('snapshot', { status: { state: 'idle', effective_session_settings: { max_strike_distance_points: 100 },
    session: { snapshot: { paper: {} } } }, candles: [], signals: [], trades: [] });
  fireEvent.click(screen.getByRole('button', { name: 'Settings' }));
  expect(await screen.findByLabelText('max_strike_distance_points')).toHaveValue(100);
  expect(screen.getByText('Session: 100')).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText('max_strike_distance_points'), { target: { value: '50' } });
  fireEvent.click(screen.getByRole('button', { name: 'Save next-session settings' }));
  await waitFor(() => expect(fetch).toHaveBeenCalledWith('/api/settings', expect.objectContaining({ method: 'PUT', body: JSON.stringify({ target_rupees: 10, stop_rupees: 5, max_strike_distance_points: 50 }) })));
  expect(screen.getByText(/not a ₹100 option-premium limit/)).toBeInTheDocument();
});
