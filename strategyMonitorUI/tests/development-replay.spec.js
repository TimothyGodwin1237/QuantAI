import { test, expect } from '@playwright/test';

test('frozen development model offers 2026 replay and retains historical-evaluation status', async ({ page, request }) => {
  test.skip(process.env.REPLAY_DATABASE_TEST !== '1', 'Requires saved frozen model and historical database.');
  const response = await request.get('http://127.0.0.1:3002/api/models');
  const { models } = await response.json();
  const model = models.find(m => m.architecture === 'raw_event_v2');
  expect(model).toBeTruthy();
  const errors = []; page.on('pageerror', error => errors.push(error.message));
  await page.goto('/');
  await page.getByLabel('Entry AI model', { exact: true }).selectOption(model.id);
  await expect(page.getByText(/Frozen model developed using 2020/)).toBeVisible();
  await page.getByLabel('From date', { exact: true }).fill('2019-12-31');
  await page.getByLabel('To date', { exact: true }).fill('2019-12-31');
  await expect(page.getByRole('button', { name: 'Play', exact: true })).toBeDisabled();
  await page.getByLabel('From date', { exact: true }).fill('2025-12-31');
  await page.getByLabel('To date', { exact: true }).fill('2025-12-31');
  await expect(page.getByRole('button', { name: 'Play', exact: true })).toBeEnabled();
  await page.getByLabel('From date', { exact: true }).fill('2026-01-02');
  await page.getByLabel('To date', { exact: true }).fill('2026-01-02');
  await page.getByLabel('Fast-forward speed').selectOption('max');
  await expect(page.getByRole('button', { name: 'Play', exact: true })).toBeEnabled();
  await page.getByRole('button', { name: 'Play', exact: true }).click();
  await expect(page.getByText(/^complete \|/)).toBeVisible({ timeout: 90000 });
  await page.getByRole('button', { name: 'Split View', exact: true }).click();
  await expect(page.locator('canvas').first()).toBeVisible();
  await expect(page.locator('table.border-collapse')).toBeVisible();
  expect(errors).toEqual([]);
});

test('development dates replay normally through the current model without external data files', async ({ page, request }) => {
  test.skip(process.env.REPLAY_DATABASE_TEST !== '1', 'Requires database and saved current model.');
  const { models } = await (await request.get('http://127.0.0.1:3002/api/models')).json();
  const model = models.find(m => m.storage_version === 'compact_model_inputs_v1') || models.find(m => m.architecture === 'raw_event_v2');
  expect(model).toBeTruthy();
  await page.goto('/');
  await page.getByLabel('Entry AI model', { exact: true }).selectOption(model.id);
  await page.getByLabel('From date', { exact: true }).fill('2025-08-08');
  await page.getByLabel('To date', { exact: true }).fill('2025-08-08');
  await page.getByLabel('Fast-forward speed').selectOption('max');
  await expect(page.getByRole('button', { name: 'Play', exact: true })).toBeEnabled();
  await page.getByRole('button', { name: 'Play', exact: true }).click();
  await expect(page.getByText(/^complete \|/)).toBeVisible({ timeout: 90000 });
  await expect(page.getByLabel('Replay progress')).toHaveAttribute('value', '375');
  await page.getByRole('button', { name: 'Table View', exact: true }).click();
  await page.getByRole('button', { name: /Days with Signals/ }).click();
  await expect(page.locator('tr[aria-label^="Show candle"]')).toHaveCount(3);
});
