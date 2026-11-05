import { test, expect } from '@playwright/test';

test('selecting CALL candle row displays View Premiums and defaults to CALL (CE)', async ({ page }) => {
  const errors = [];
  page.on('pageerror', (err) => errors.push(err.message));
  await page.setViewportSize({ width: 1600, height: 1000 });

  const candles = [
    {
      timestamp: '2024-08-08T04:45:00.000Z',
      open: 24105.5,
      high: 24115.0,
      low: 24095.0,
      close: 24102.5,
      volume: 15420,
      ai_signal: 'CALL',
      move_score: 0.95,
      call_score: 0.92,
      put_score: 0.08,
      reason: 'momentum_expansion'
    }
  ];

  await page.route('**/api/health', (route) =>
    route.fulfill({ json: { database: { candleCount: 1 } } })
  );

  await page.route('**/api/models', (route) =>
    route.fulfill({
      json: {
        models: [
          {
            id: 'sniper-v1',
            deployment_eligible: true,
            policy: { move_threshold: 0.6, call_threshold: 0.55, put_threshold: 0.55 }
          }
        ]
      }
    })
  );

  await page.route('**/api/option-candles*', (route) => {
    return route.fulfill({
      json: {
        success: true,
        symbol: 'NIFTY',
        option_type: 'CALL',
        strike: 24100,
        expiry_date: '2024-08-08',
        total_candles: 1,
        matching_candle: {
          timestamp: '2024-08-08T04:45:00.000Z',
          open: 112.5,
          high: 118.0,
          low: 109.5,
          close: 115.0,
          volume: 24500
        },
        candles: [
          {
            timestamp: '2024-08-08T04:45:00.000Z',
            open: 112.5,
            high: 118.0,
            low: 109.5,
            close: 115.0,
            volume: 24500
          }
        ]
      }
    });
  });

  await page.routeWebSocket('**/ws/replay', (ws) => {
    ws.onMessage((raw) => {
      const msg = JSON.parse(raw);
      if (msg.action === 'play') {
        ws.send(JSON.stringify({ type: 'ready', model: { id: 'sniper-v1' } }));
        ws.send(JSON.stringify({ type: 'candle', candle: candles[0], sequence: 1, total: 1 }));
        ws.send(JSON.stringify({ type: 'status', state: 'complete', processed: 1, total: 1, speed: 1 }));
      }
    });
  });

  await page.goto('/');

  const playBtn = page.getByRole('button', { name: 'Play', exact: true });
  await expect(playBtn).toBeEnabled();
  await playBtn.click();

  const splitViewBtn = page.getByRole('button', { name: 'Split View', exact: true });
  await expect(splitViewBtn).toBeVisible();
  await splitViewBtn.click();

  const candleViewBtn = page.getByRole('button', { name: /Candle View/i });
  if (await candleViewBtn.isVisible()) {
    await candleViewBtn.click();
  }

  const row = page.locator('tr[aria-label^="Show candle"]').first();
  await expect(row).toBeVisible();
  await row.click();

  const viewPremiumsBtn = row.getByRole('button', { name: /view premiums/i });
  await expect(viewPremiumsBtn).toBeVisible();
  await viewPremiumsBtn.click();

  const dialog = page.getByRole('dialog', { name: /option premium analysis/i });
  await expect(dialog).toBeVisible();

  // CALL (CE) should be selected by default for CALL candle
  const callTab = dialog.getByRole('tab', { name: /call/i });
  await expect(callTab).toHaveAttribute('aria-selected', 'true');

  // Verify ITM, ATM, and OTM strike tabs are rendered
  const atmTab = dialog.getByRole('tab', { name: /atm/i });
  await expect(atmTab).toBeVisible();
  await expect(atmTab).toHaveAttribute('aria-selected', 'true');

  const itmTab = dialog.getByRole('tab', { name: /itm-1/i });
  await expect(itmTab).toBeVisible();

  const otmTab = dialog.getByRole('tab', { name: /otm\+1/i });
  await expect(otmTab).toBeVisible();

  // Clicking ITM tab should select it
  await itmTab.click();
  await expect(itmTab).toHaveAttribute('aria-selected', 'true');
  await expect(atmTab).toHaveAttribute('aria-selected', 'false');

  await page.keyboard.press('Escape');
  await expect(dialog).not.toBeVisible();

  expect(errors).toHaveLength(0);
});

test('selecting PUT candle row automatically defaults to PUT (PE)', async ({ page }) => {
  const errors = [];
  page.on('pageerror', (err) => errors.push(err.message));
  await page.setViewportSize({ width: 1600, height: 1000 });

  const candles = [
    {
      timestamp: '2024-08-08T05:30:00.000Z',
      open: 24200.0,
      high: 24205.0,
      low: 24180.0,
      close: 24190.0,
      volume: 18200,
      ai_signal: 'PUT',
      move_score: 0.96,
      call_score: 0.04,
      put_score: 0.96,
      reason: 'bearish_breakdown'
    }
  ];

  await page.route('**/api/health', (route) =>
    route.fulfill({ json: { database: { candleCount: 1 } } })
  );

  await page.route('**/api/models', (route) =>
    route.fulfill({
      json: {
        models: [
          {
            id: 'sniper-v1',
            deployment_eligible: true,
            policy: { move_threshold: 0.6, call_threshold: 0.55, put_threshold: 0.55 }
          }
        ]
      }
    })
  );

  await page.route('**/api/option-candles*', (route) => {
    return route.fulfill({
      json: {
        success: true,
        symbol: 'NIFTY',
        option_type: 'PUT',
        strike: 24200,
        expiry_date: '2024-08-08',
        total_candles: 1,
        matching_candle: {
          timestamp: '2024-08-08T05:30:00.000Z',
          open: 98.0,
          high: 105.0,
          low: 95.0,
          close: 102.5,
          volume: 32000
        },
        candles: [
          {
            timestamp: '2024-08-08T05:30:00.000Z',
            open: 98.0,
            high: 105.0,
            low: 95.0,
            close: 102.5,
            volume: 32000
          }
        ]
      }
    });
  });

  await page.routeWebSocket('**/ws/replay', (ws) => {
    ws.onMessage((raw) => {
      const msg = JSON.parse(raw);
      if (msg.action === 'play') {
        ws.send(JSON.stringify({ type: 'ready', model: { id: 'sniper-v1' } }));
        ws.send(JSON.stringify({ type: 'candle', candle: candles[0], sequence: 1, total: 1 }));
        ws.send(JSON.stringify({ type: 'status', state: 'complete', processed: 1, total: 1, speed: 1 }));
      }
    });
  });

  await page.goto('/');

  const playBtn = page.getByRole('button', { name: 'Play', exact: true });
  await expect(playBtn).toBeEnabled();
  await playBtn.click();

  const splitViewBtn = page.getByRole('button', { name: 'Split View', exact: true });
  await expect(splitViewBtn).toBeVisible();
  await splitViewBtn.click();

  const candleViewBtn = page.getByRole('button', { name: /Candle View/i });
  if (await candleViewBtn.isVisible()) {
    await candleViewBtn.click();
  }

  const row = page.locator('tr[aria-label^="Show candle"]').first();
  await expect(row).toBeVisible();
  await row.click();

  const viewPremiumsBtn = row.getByRole('button', { name: /view premiums/i });
  await expect(viewPremiumsBtn).toBeVisible();
  await viewPremiumsBtn.click();

  const dialog = page.getByRole('dialog', { name: /option premium analysis/i });
  await expect(dialog).toBeVisible();

  // For a PUT row, PUT (PE) must be automatically selected by default!
  const putTab = dialog.getByRole('tab', { name: /put/i });
  await expect(putTab).toHaveAttribute('aria-selected', 'true');

  await page.keyboard.press('Escape');
  await expect(dialog).not.toBeVisible();

  expect(errors).toHaveLength(0);
});
