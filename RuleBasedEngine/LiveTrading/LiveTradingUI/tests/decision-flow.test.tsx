import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, expect, test } from 'vitest';
import DecisionFlow from '../src/DecisionFlow';

afterEach(cleanup);

test('NO TRADE diagnostic checks identify the hypothetical side separately', () => {
  render(<DecisionFlow detail={{ id: 99, signal: 'NO TRADE', status: 'NO_TRADE', kind: 'RULE',
    data: { option_diagnostics: { status: 'COMPLETED' } }, reasons: [{ id: 1,
    stage: 'DIAGNOSTIC_READINESS', side: 'PUT', code: 'DELTA_SIDE', status: 'PASS',
    observed: { hypothetical_side: 'PUT', greeks: { greeks: { delta: -.5 } } } }] }} failedOnly={false}/>);
  expect(screen.getByText(/PUT hypothetical only/)).toBeInTheDocument();
  expect(screen.getByText('Signal / hypothetical side')).toBeInTheDocument();
  expect(screen.getByText('Actual rule signal')).toBeInTheDocument();
});
const at = '2026-11-16T04:30:00Z';
const base = { id: 1, kind: 'RULE', signal: 'NO TRADE', status: 'NO_TRADE', as_of: at,
  summary: 'ADX_STRENGTH', failed_stage: 'RULES',
  data: { decision: { as_of: at, price: 25216, open: 25210, high: 25220, low: 25209, close: 25216, candle_timeframe: '1m' },
    response: { diagnostics: { observed: { adx: 20 }, required: { adx_threshold: 25 } } } },
  session_snapshot: { rule: { name: 'Frozen A5', version: 3, parameters: { adx_threshold: 99 } } },
  reasons: [
    { id: 1, stage: 'RULES', side: 'CALL', code: 'ADX_STRENGTH', status: 'FAIL', message: 'ADX below required threshold.', observed: { adx: 20 }, expected: { adx_threshold: 25 }, at },
    { id: 2, stage: 'RULES', side: 'PUT', code: 'PRICE_VS_FAST_EMA', status: 'PASS', message: 'Below fast EMA.', observed: { close: 25216, ema_fast: 25219 }, at },
    { id: 3, stage: 'RULE_DECISION', code: 'FINAL_SIGNAL', status: 'INFO', message: 'Shared rule engine returned NO TRADE.', observed: 'NO TRADE', at },
    { id: 4, stage: 'PAPER_ENTRY', code: 'NOT_REACHED', status: 'SKIPPED', message: 'No paper entry attempted.', at }
  ] };

test('tree shows recorded inputs, parallel branches, actual versus frozen expected result and skipped steps', () => {
  const { container } = render(<DecisionFlow detail={base} failedOnly={false}/>);
  expect(screen.getByLabelText('Decision flowchart')).toBeInTheDocument();
  expect(screen.getByText('1 · Market input')).toBeInTheDocument();
  expect(screen.getByText('Frozen A5 · v3')).toBeInTheDocument();
  expect(screen.getByText('CALL branch')).toBeInTheDocument();
  expect(screen.getByText('PUT branch')).toBeInTheDocument();
  const check = container.querySelector('.check-fail')!;
  expect(within(check as HTMLElement).getByText('20')).toBeInTheDocument();
  expect(within(check as HTMLElement).getByText('ADX > 25 (strictly greater).')).toBeInTheDocument();
  expect(within(check as HTMLElement).getByText('FAIL · criterion not met / step failed')).toBeInTheDocument();
  expect(screen.getByText('SKIPPED · not executed')).toBeInTheDocument();
  expect(container.querySelector('.check-fail')).toHaveAttribute('open');
  expect(container.querySelector('.check-pass')).not.toHaveAttribute('open');
  expect(screen.getByText('Final recorded output')).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Collapse all steps' }));
  expect(container.querySelectorAll('details[data-flow-node][open]')).toHaveLength(0);
  fireEvent.click(screen.getByRole('button', { name: 'Expand all steps' }));
  expect(container.querySelectorAll('details[data-flow-node][open]').length).toBeGreaterThan(4);
});

test('failure-only view retains the path but hides passed and skipped check records', () => {
  render(<DecisionFlow detail={base} failedOnly/>);
  expect(screen.getByText('ADX below required threshold.')).toBeInTheDocument();
  expect(screen.queryByText('Below fast EMA.')).not.toBeInTheDocument();
  expect(screen.queryByText('No paper entry attempted.')).not.toBeInTheDocument();
  expect(screen.getByText('Final recorded output')).toBeInTheDocument();
});

test('guard failures explicitly say the rules were not evaluated, without inventing input data', () => {
  render(<DecisionFlow detail={{ ...base, kind: 'DATA_GUARD:STALE_CANDLES', data: {}, session_snapshot: {},
    reasons: [{ id: 1, stage: 'DATA_GUARD', code: 'STALE_CANDLES', status: 'FAIL', message: 'Candles are stale.', at }] }} failedOnly={false}/>);
  expect(screen.getByText(/Rule evaluation was not performed/)).toBeInTheDocument();
  expect(screen.getAllByText('Not recorded').length).toBeGreaterThan(3);
  expect(screen.queryByText('CALL branch')).not.toBeInTheDocument();
});

test('repeated execution stages retain their recorded attempt order', () => {
  const { container } = render(<DecisionFlow detail={{ ...base, signal: 'CALL', status: 'REJECTED', reasons: [
    { id: 1, stage: 'CONTRACT_SELECTION', code: 'FIRST_CANDIDATE', status: 'INFO', message: 'First candidate.', at },
    { id: 2, stage: 'QUOTE_AND_RISK', code: 'SPREAD_LIMIT', status: 'FAIL', message: 'Wide spread.', observed: { quote: { bid: 100, ask: 102 } }, expected: { max_spread: .5 }, at },
    { id: 3, stage: 'CONTRACT_SELECTION', code: 'NEXT_CANDIDATE', status: 'INFO', message: 'Next candidate.', at }
  ] }} failedOnly={false}/>);
  const steps = [...container.querySelectorAll('.flow-step')];
  expect(steps).toHaveLength(3);
  expect(steps[0]).toHaveTextContent('First candidate.');
  expect(steps[1]).toHaveTextContent('Ask − bid ≤ ₹0.5.');
  expect(steps[2]).toHaveTextContent('Next candidate.');
});

test('quote freshness shows saved raw encoding, UTC-normalized time, actual age and strict limit', () => {
  render(<DecisionFlow detail={{ ...base, signal: 'PUT', status: 'REJECTED', reasons: [
    { id: 1, stage: 'QUOTE_AND_RISK', code: 'FRESH_TRADE_AT', status: 'FAIL', message: 'Timestamp rejected.', at,
      observed: { quote: { trade_at: '2026-11-16T04:30:01Z', trade_at_raw: 1794823201, trade_time_encoding: 'DHAN_WS_IST_WALL_EPOCH', trade_time_error: null },
        report: { quote_timing: { trade_age_seconds: -.4 } } }, expected: { quote_max_age_seconds: 5 } }
  ] }} failedOnly={false}/>);
  expect(screen.getByText('DHAN_WS_IST_WALL_EPOCH')).toBeInTheDocument();
  expect(screen.getByText('-0.4')).toBeInTheDocument();
  expect(screen.getByText(/Missing, invalid and future-dated timestamps must fail/)).toBeInTheDocument();
});

test('contract screening explains the saved distance window and reference', () => {
  render(<DecisionFlow detail={{ ...base, signal: 'PUT', status: 'REJECTED', reasons: [
    { id: 1, stage: 'CONTRACT_SELECTION', code: 'CONTRACT_SCREENING', status: 'FAIL', message: 'No nearby contracts qualified.', at,
      observed: { expiry: '2026-11-17', selection_policy: { version: 'near_atm_v2', reference_price: 25184.2, reference_source: 'OPTION_CHAIN_UNDERLYING', max_strike_distance_points: 100 },
        contracts: [], rejected_by_filter: { STRIKE_DISTANCE: 3 } }, expected: { delta_min: .4, delta_max: .6 } }
  ] }} failedOnly={false}/>);
  expect(screen.getByText('near_atm_v2')).toBeInTheDocument();
  expect(screen.getByText(/First restrict absolute strike distance to 100 NIFTY points/)).toBeInTheDocument();
});
