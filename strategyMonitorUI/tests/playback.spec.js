import { test, expect } from '@playwright/test';
import { appendCandleHistory } from '../src/services/candleHistory';

const candles = [
  { timestamp: '2024-08-09T03:45:00.000Z', ai_signal: 'CALL' },
  { timestamp: '2024-08-12T03:45:00.000Z', ai_signal: 'PUT' },
  { timestamp: '2024-08-12T03:46:00.000Z', ai_signal: 'NO_TRADE' },
].map((c, index) => ({ ...c, open: 24000 + index, high: 24005 + index, low: 23995 + index,
  close: 24001 + index, volume: 1000, move_score: .99, call_score: .99, put_score: .01, reason: 'policy_decision' }));

async function setupReplay(page, modelOverrides = {}) {
  const commands = [], sockets = [];
  const model = { id: 'sniper-diagnostic', deployment_eligible: false, validation_resolved_precision: 1, test_resolved_precision: 1,
    policy_profile: 'active_moves', test_signals_per_session: 2.4,
    validation_resolved_signal_count: 8, test_resolved_signal_count: 1,
    validation_signal_count: 30, test_signal_count: 12,
    validation_strict_precision: 8 / 30, test_strict_precision: 1 / 12, ...modelOverrides };
  let replayId = 0, state = 'idle', processed = 0, speed = 50;
  const send = (type, body = {}) => sockets.at(-1).send(JSON.stringify({ type, replay_id: String(replayId), ...body }));
  const status = () => send('status', { state, processed, total: state === 'idle' ? 0 : candles.length, speed });
  const emitCandle = (index, extra = {}) => send('candle', { sequence: index + 1, total: candles.length, candle: candles[index], ...extra });
  await page.route('**/api/health', route => route.fulfill({ json: { database: { candleCount: 3 } } }));
  await page.route('**/api/models', route => route.fulfill({ json: { models: [model] } }));
  await page.routeWebSocket('**/ws/replay', ws => {
    sockets.push(ws); state = 'idle'; processed = 0; status();
    ws.onMessage(raw => {
      const command = JSON.parse(raw); commands.push(command);
      if (command.action === 'play') {
        if (state === 'paused') {
          state = 'playing'; status();
          emitCandle(1); emitCandle(2); processed = 3; state = 'complete'; status();
        } else {
          replayId++; send('reset'); state = 'playing'; processed = 0;
          send('ready', { model, warmup_candles: 750,
            calendar: { warmup_sessions: 2, previous_trading_date: '2024-08-08' } });
          status(); emitCandle(0); processed = 1;
        }
      } else if (command.action === 'pause') { state = 'paused'; status(); }
      else if (command.action === 'speed') { speed = command.speed; status(); }
      else if (command.action === 'reset') {
        // These frames represent output buffered before Reset reached the API.
        emitCandle(1); const oldId = String(replayId); replayId++;
        send('reset'); processed = 0; state = 'idle'; status();
        emitCandle(2, { replay_id: oldId });
      }
    });
  });
  await page.goto('/');
  await expect(page.getByRole('button', { name: 'Play', exact: true })).toBeEnabled();
  return { commands, emitCandle, sockets, send };
}

test('playback controls keep table and chart synchronized across a weekend', async ({ page }, testInfo) => {
  const errors = [];
  await page.setViewportSize({ width: 1600, height: 1000 });
  page.on('pageerror', error => errors.push(error.message));
  const replay = await setupReplay(page);
  await expect(page.getByLabel('Fast-forward speed').locator('option')).toHaveText(['1x', '5x', '10x', '50x', 'Max Speed']);
  await page.getByLabel('Fast-forward speed').selectOption('1');
  await page.getByRole('button', { name: 'Play', exact: true }).click();
  await expect(page.getByLabel('Replay progress')).toHaveAttribute('value', '1');
  await expect(page.getByText(/Previous trading session:/)).toContainText('2024-08-08');
  await expect(page.getByText(/Diagnostic model:/)).toBeVisible();
  await expect(page.getByText(/Active movement model/)).toContainText('2–3 signals per trading session');
  await expect(page.getByText(/Active movement model/)).toContainText('2.40 per session');
  await expect(page.getByText(/Diagnostic model:/)).toContainText('precision, sample support, and trade frequency');
  await expect(page.getByText(/Measured resolved precision:/)).toContainText('validation 100.0% (8 resolved / 30 total signals); test 100.0% (1 resolved / 12 total signals)');
  await expect(page.getByText(/Correct signals \/ all signals/)).toContainText('validation 26.7%; test 8.3%');
  await page.getByRole('button', { name: 'Pause', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Resume', exact: true })).toBeEnabled();
  await page.getByLabel('Fast-forward speed').selectOption('max');
  await expect(page.getByLabel('Replay progress')).toHaveAttribute('value', '1');
  await page.getByRole('button', { name: 'Table View', exact: true }).click();
  await expect(page.locator('tr[aria-label^="Show candle"]')).toHaveCount(1);
  await expect(page.locator('table')).toContainText('2024-08-09 09:15 IST');
  await page.getByRole('button', { name: 'Resume', exact: true }).click();
  await expect(page.getByLabel('Replay progress')).toHaveAttribute('value', '3');
  await expect(page.locator('tr[aria-label^="Show candle"]')).toHaveCount(3);
  await expect(page.locator('table')).toContainText('CALL');
  await expect(page.locator('table')).toContainText('PUT');
  await expect(page.locator('table')).toContainText('NO_TRADE');
  await page.getByRole('button', { name: /Day View/ }).click();
  await expect(page.getByText(/Showing.*trading days in selected/)).toContainText('2');
  await page.getByRole('button', { name: /Candle View/ }).click();
  await page.locator('tr[aria-label^="Show candle"]').first().click();
  await expect(page.locator('canvas').first()).toBeVisible();
  await expect(page.getByTestId('focused-candle')).toContainText('2024-08-12 09:16 IST');
  await expect(page.getByRole('button', { name: 'Chart View', exact: true })).toHaveAttribute('aria-pressed', 'true');
  expect(replay.commands.find(c => c.action === 'play')).toMatchObject({ from_date: '2024-08-08', to_date: '2024-08-12', speed: 1, model_id: 'sniper-diagnostic' });
  expect(replay.commands).toContainEqual({ action: 'speed', speed: 'max' });
  await page.getByRole('button', { name: 'Split View', exact: true }).click();
  await expect(page.locator('canvas').first()).toBeVisible();
  await expect(page.locator('table.border-collapse')).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await page.evaluate(() => window.scrollTo({ top: 0, behavior: 'instant' }));
  await expect.poll(() => page.evaluate(() => window.scrollY)).toBe(0);
  await page.screenshot({ path: testInfo.outputPath('replay-desktop.png'), fullPage: true });
  expect(errors).toEqual([]);
});

test('precision-first profile leads with all-signal accuracy and never shows a daily quota', async ({ page }) => {
  await setupReplay(page, { policy_profile: 'precision_first', target_signals_per_session: null,
    test_signals_per_session: .8,
    policy: { move_threshold: .6, call_threshold: .8, put_threshold: .8, minimum_direction_margin: .25 } });
  await expect(page.getByText(/Precision-first model/)).toContainText('No daily trade minimum');
  await expect(page.getByText(/Precision-first model/)).toContainText('Acceptance target: at least 80%');
  await expect(page.getByText(/Precision-first model/)).toContainText('0.80 per session');
  await expect(page.getByText(/Active movement model/)).toHaveCount(0);
  await expect(page.getByText(/Confidence filters:/)).toContainText('MOVE ≥ 0.60 | CALL ≥ 0.80 | PUT ≥ 0.80 | Direction gap ≥ 0.25');
  await expect(page.getByText(/Diagnostic model:/)).toContainText('precision and sample support');
  const paragraphs = await page.locator('section').first().locator('p').allTextContents();
  expect(paragraphs.findIndex(text => text.includes('Correct signals / all signals')))
    .toBeLessThan(paragraphs.findIndex(text => text.includes('Measured resolved precision:')));
  await expect(page.getByText(/Correct signals \/ all signals/)).toContainText('test 8.3%');
  await page.getByRole('button', { name: 'Play', exact: true }).click();
  await expect(page.getByText(/Precision-first model/)).toBeVisible();
  await expect(page.getByText(/Confidence filters:/)).toContainText('Model confidence scores are not measured win probabilities');
});

test('reset discards queued and stale replay frames and accepts a fresh replay', async ({ page }) => {
  const replay = await setupReplay(page);
  await page.getByRole('button', { name: 'Play', exact: true }).click();
  await expect(page.getByLabel('Replay progress')).toHaveAttribute('value', '1');
  replay.emitCandle(0);
  await page.getByRole('button', { name: 'Table View', exact: true }).click();
  await expect(page.locator('tr[aria-label^="Show candle"]')).toHaveCount(1);
  await page.getByRole('button', { name: 'Reset', exact: true }).click();
  await expect(page.getByLabel('Replay progress')).toHaveAttribute('value', '0');
  await expect(page.getByText('Waiting for first candle')).toBeVisible();
  await expect(page.locator('tr[aria-label^="Show candle"]')).toHaveCount(0);
  await page.getByRole('button', { name: 'Play', exact: true }).click();
  await expect(page.getByLabel('Replay progress')).toHaveAttribute('value', '1');
  await expect(page.locator('tr[aria-label^="Show candle"]')).toHaveCount(1);
});

test('invalid ranges cannot play and disconnected streams can reconnect', async ({ page }) => {
  const replay = await setupReplay(page);
  await page.getByLabel('From date', { exact: true }).fill('2024-08-15');
  await expect(page.getByRole('button', { name: 'Play', exact: true })).toBeDisabled();
  await page.getByLabel('To date', { exact: true }).fill('2024-08-16');
  await expect(page.getByRole('button', { name: 'Play', exact: true })).toBeEnabled();
  replay.sockets.at(-1).close();
  await expect(page.getByRole('button', { name: 'Reconnect', exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Play', exact: true })).toBeDisabled();
  await page.getByRole('button', { name: 'Reconnect', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Play', exact: true })).toBeEnabled();
  await expect(page.getByRole('button', { name: 'Reconnect', exact: true })).toHaveCount(0);
});

test('long replays retain every candle and signal trace without mutating earlier state', () => {
  const makeCandle = (index, signal = 'NO_TRADE') => ({ ...candles[0], timestamp: String(index),
    ai_signal: signal, pipeline_trace: { features: [index], final_signal: signal } });
  const previous = [makeCandle(0), makeCandle(1, 'CALL')];
  const next = appendCandleHistory(previous, [makeCandle(2), makeCandle(3), makeCandle(4, 'PUT')], 2);
  expect(next).toHaveLength(5);
  expect(next[0].pipeline_trace).toBeNull();
  expect(next[2].trace_retention).toBe('expired');
  expect(next[0]).toMatchObject({ open: 24000, close: 24001, ai_signal: 'NO_TRADE', move_score: .99 });
  expect(next[1].pipeline_trace.final_signal).toBe('CALL');
  expect(next[3].pipeline_trace.features).toEqual([3]);
  expect(next[4].pipeline_trace.final_signal).toBe('PUT');
  expect(previous[0].pipeline_trace.features).toEqual([0]);
  const extended = appendCandleHistory(next, [makeCandle(5)], 2);
  expect(extended[3].pipeline_trace).toBeNull();
  expect(next[3].pipeline_trace.features).toEqual([3]);
});
