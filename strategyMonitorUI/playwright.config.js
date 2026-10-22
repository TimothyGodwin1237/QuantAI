import { defineConfig } from '@playwright/test';

const databaseReplay = process.env.REPLAY_DATABASE_TEST === '1';

export default defineConfig({
  testDir: './tests', timeout: 120000, workers: 1,
  use: { baseURL: 'http://127.0.0.1:3003', browserName: 'chromium', channel: 'msedge', headless: true },
  webServer: [
    ...(databaseReplay ? [{ command: 'npm --prefix ../strategyMonitorAPI start',
      url: 'http://127.0.0.1:3002/api/health', timeout: 30000, reuseExistingServer: true }] : []),
    { command: 'npm run dev -- --host 127.0.0.1',
      url: 'http://127.0.0.1:3003', env: { VITE_API_ORIGIN: 'http://127.0.0.1:3002' }, timeout: 30000, reuseExistingServer: true },
  ],
});
