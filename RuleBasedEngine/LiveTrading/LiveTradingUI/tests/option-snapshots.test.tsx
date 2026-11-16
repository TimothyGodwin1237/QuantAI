import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, expect, test, vi } from 'vitest';
import OptionSnapshots from '../src/OptionSnapshots';

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
const detail = { id: 90, data: { option_diagnostics: { status: 'COMPLETED', read_only: true } }, option_snapshots: [{ id: 1 }] };
test('NO TRADE can view saved CE/PE premiums without any execution or broker request', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => ({ ok: true, json: async () => [
    { id: 1, kind: 'OPTION_CHAIN', at: '2026-11-16T04:30:00Z', data: { expiry: '2026-11-17', response: { data: { last_price: 25184.2,
      oc: { '25200': { ce: { last_price: 70, top_bid_price: 69.9, top_ask_price: 70.1 }, pe: { last_price: 88.7, top_bid_price: 88.6, top_ask_price: 88.85 } },
            '26650': { pe: { last_price: 1485 } } } } } } },
    { id: 2, kind: 'PREMIUM_QUOTES', at: '2026-11-16T04:30:00Z', data: { quotes: { '45395': { bid: 88.65, ask: 88.85, trade_at: null, trade_time_error: 'MISSING_TRADE_TIME' } } } }
  ] })));
  render(<OptionSnapshots detail={detail}/>);
  expect(fetch).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole('button', { name: /Load saved option chain/ }));
  expect(await screen.findByRole('cell', { name: '25200' })).toBeInTheDocument();
  expect(screen.getByRole('cell', { name: '88.6 / 88.85' })).toBeInTheDocument();
  expect(screen.queryByRole('cell', { name: '26650' })).not.toBeInTheDocument();
  fireEvent.click(screen.getByLabelText('Show nearby strikes only'));
  expect(screen.getByRole('cell', { name: '26650' })).toBeInTheDocument();
  expect(fetch).toHaveBeenCalledWith('/api/decisions/90/option-snapshots');
  expect(screen.getByText(/not historical fills or a new CALL\/PUT prediction/)).toBeInTheDocument();
});

test('missing history and failed snapshot request do not invent premiums', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => ({ ok: false, json: async () => ({ error: 'Snapshot unavailable' }) })));
  const view = render(<OptionSnapshots detail={{ id: 1 }}/>);
  expect(screen.getByText(/Not recorded for this older decision/)).toBeInTheDocument();
  expect(screen.queryByRole('button')).not.toBeInTheDocument();
  view.rerender(<OptionSnapshots detail={detail}/>);
  fireEvent.click(screen.getByRole('button', { name: /Load saved option chain/ }));
  await waitFor(() => expect(screen.getByRole('alert')).toHaveTextContent('Snapshot unavailable'));
  expect(screen.queryByRole('table')).not.toBeInTheDocument();
});
