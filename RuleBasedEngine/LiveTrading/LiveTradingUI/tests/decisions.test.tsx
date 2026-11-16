import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, expect, test, vi } from 'vitest';
import DecisionLog from '../src/DecisionLog';

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
const row = { id: 7, signal: 'NO TRADE', as_of: '2026-11-16T04:30:00Z', kind: 'RULE', status: 'NO_TRADE', failed_stage: 'RULES', summary: 'ADX_STRENGTH' };
const detail = { ...row, reasons: [
  { id: 1, stage: 'RULES', side: 'CALL', code: 'ADX_STRENGTH', status: 'FAIL', message: 'ADX must exceed 25.', at: row.as_of, observed: { adx: 20 }, expected: { adx_threshold: 25 } },
  { id: 2, stage: 'PAPER_ENTRY', code: 'NOT_REACHED', status: 'SKIPPED', message: 'Not attempted because the rule engine returned NO TRADE.', at: row.as_of }
] };

test('unified log filters on server, shows staged reasons and refreshes on websocket revision', async () => {
  vi.stubGlobal('fetch', vi.fn(async (url: string) => ({ ok: true, json: async () => url === '/api/decisions/7' ? detail : { items: [row], total: 1, counts: { 'NO TRADE': 1 } } })));
  const view = render(<DecisionLog revision={0}/>);
  fireEvent.click(await screen.findByRole('button', { name: 'Inspect reasons' }));
  expect(await screen.findByRole('dialog', { name: 'Decision reasons' })).toBeInTheDocument();
  expect(screen.getByText('ADX must exceed 25.')).toBeInTheDocument();
  expect(screen.getByText('Not attempted because the rule engine returned NO TRADE.')).toBeInTheDocument();
  fireEvent.click(screen.getByLabelText('Show failed checks only'));
  expect(screen.queryByText('Not attempted because the rule engine returned NO TRADE.')).not.toBeInTheDocument();
  fireEvent.click(screen.getByLabelText('Close decision reasons'));
  fireEvent.change(screen.getByLabelText('Decision signal'), { target: { value: 'NO TRADE' } });
  fireEvent.change(screen.getByLabelText('Search decision reasons'), { target: { value: 'ADX' } });
  await waitFor(() => expect((fetch as any).mock.calls.some(([url]: [string]) => url.includes('signal=NO+TRADE') && url.includes('search=ADX'))).toBe(true));
  const calls = (fetch as any).mock.calls.length;
  view.rerender(<DecisionLog revision={1}/>);
  await waitFor(() => expect((fetch as any).mock.calls.length).toBeGreaterThan(calls));
});

test('API errors are visible and never replaced by fabricated records', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => ({ ok: false, json: async () => ({ error: 'Database unavailable' }) })));
  render(<DecisionLog revision={0}/>);
  expect(await screen.findByRole('alert')).toHaveTextContent('Database unavailable');
  expect(screen.queryByRole('button', { name: 'Inspect reasons' })).not.toBeInTheDocument();
});
