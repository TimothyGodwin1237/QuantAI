import { expect, test } from '@playwright/test';
import { existsSync, readFileSync } from 'node:fs';
import { resolve } from 'node:path';

test('real paper dashboard, database instruments and responsive websocket chart', async ({ page }) => {
  test.setTimeout(60000);
  const errors: string[] = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.goto('/');
  await expect(page.getByText('PAPER ONLY', { exact: true })).toBeVisible();
  await expect(page.getByText('Dashboard connected', { exact: true })).toBeVisible();
  await expect(page.locator('.chart canvas').first()).toBeVisible({ timeout: 30000 });
  await expect(page.getByRole('button', { name: 'Check live data', exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Instruments', exact: true }).click();
  await expect(page.locator('tbody tr').first()).toBeVisible();
  await expect(page.locator('tbody tr').first()).toContainText('NIFTY');
  await page.getByRole('button', { name: 'Settings', exact: true }).click();
  await expect(page.getByLabel('target_rupees', { exact: true })).toHaveValue('10');
  await expect(page.getByLabel('stop_rupees', { exact: true })).toHaveValue('5');
  await expect(page.getByLabel('max_strike_distance_points', { exact: true })).toHaveValue('100');
  await expect(page.getByText(/not a ₹100 option-premium limit/)).toBeVisible();
  await page.getByRole('button', { name: 'Overview', exact: true }).click();
  await page.screenshot({ path: 'tests/browser/live-desktop.png', fullPage: true });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.waitForFunction(() => document.documentElement.scrollWidth <= window.innerWidth);
  await page.screenshot({ path: 'tests/browser/live-mobile.png', fullPage: true });
  expect(errors).toEqual([]);
});

test('real persisted decisions can be filtered and inspected without placing a trade', async ({ page }) => {
  const errors: string[] = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.goto('/');
  await page.getByRole('button', { name: 'Decision Log', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Inspect reasons' }).first()).toBeVisible();
  await page.getByLabel('Decision signal', { exact: true }).selectOption('NO TRADE');
  await expect(page.locator('.decision-log tbody tr').first()).toContainText('NO TRADE');
  await page.getByRole('button', { name: 'Inspect reasons' }).first().click();
  await expect(page.getByRole('dialog', { name: 'Decision reasons' })).toBeVisible();
  await expect(page.getByLabel('Decision flowchart', { exact: true })).toBeVisible();
  await expect(page.getByText('1 · Market input', { exact: true })).toBeVisible();
  await expect(page.getByText('CALL branch', { exact: true })).toBeVisible();
  await expect(page.getByText('PUT branch', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Collapse all steps', exact: true }).click();
  await expect(page.locator('details[data-flow-node][open]')).toHaveCount(0);
  await page.getByRole('button', { name: 'Expand all steps', exact: true }).click();
  await expect(page.locator('.audit-reason').first()).toBeVisible();
  await expect(page.locator('.flow-check').first().getByText('Actual output', { exact: true })).toBeVisible();
  await expect(page.locator('.flow-check').first().getByText('Expected output / criteria', { exact: true })).toBeVisible();
  await page.screenshot({ path: 'tests/browser/decision-reasons-desktop.png', fullPage: true });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.waitForFunction(() => document.documentElement.scrollWidth <= window.innerWidth);
  await expect(page.getByRole('dialog', { name: 'Decision reasons' })).toBeVisible();
  expect(await page.locator('.audit-modal').evaluate(element => element.scrollWidth <= element.clientWidth + 1)).toBe(true);
  await page.screenshot({ path: 'tests/browser/decision-reasons-mobile.png', fullPage: true });
  await page.getByLabel('Close decision reasons', { exact: true }).click();
  await page.screenshot({ path: 'tests/browser/decision-log-mobile.png', fullPage: true });
  expect(errors).toEqual([]);
});

test('isolated captured-broker fixture renders NO TRADE chain and both hypothetical branches', async ({ page }) => {
  const file = resolve('../LiveTradingAPI/runtime/all_decisions_broker_fixture.json');
  test.skip(!existsSync(file), 'Optional real read-only broker integration receipt is not present.');
  const fixture = JSON.parse(readFileSync(file, 'utf8'));
  test.skip(fixture.detail.data.option_diagnostics.status !== 'COMPLETED', 'Broker collection did not complete.');
  // Intercept only detail reads. This test never writes fixtures into live_trading.
  await page.route(/\/api\/decisions\/\d+(\/option-snapshots)?$/, async route => {
    const path = new URL(route.request().url()).pathname;
    await route.fulfill({ json: path.endsWith('/option-snapshots') ? fixture.snapshots :
      { ...fixture.detail, id: Number(path.split('/').at(-1)) } });
  });
  await page.goto('/');
  await page.getByRole('button', { name: 'Decision Log', exact: true }).click();
  await page.getByLabel('Decision signal', { exact: true }).selectOption('NO TRADE');
  await page.getByRole('button', { name: 'Inspect reasons' }).first().click();
  await expect(page.getByText('DIAGNOSTIC READINESS · CALL hypothetical only', { exact: true })).toBeVisible();
  await expect(page.getByText('DIAGNOSTIC READINESS · PUT hypothetical only', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: /Load saved option chain & premiums/ }).click();
  await expect(page.getByRole('columnheader', { name: 'CE LTP', exact: true })).toBeVisible();
  await expect(page.getByRole('columnheader', { name: 'PE LTP', exact: true })).toBeVisible();
  await expect(page.getByText(/Read-only diagnostics: COMPLETED/)).toBeVisible();
  await page.screenshot({ path: 'tests/browser/option-diagnostics.png', fullPage: true });
});
