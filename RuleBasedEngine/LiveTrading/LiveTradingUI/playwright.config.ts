import { defineConfig } from '@playwright/test';
export default defineConfig({ testDir: 'tests/browser', workers: 1,
  use: { baseURL: 'http://127.0.0.1:3007', channel: 'msedge', headless: true,
    viewport: { width: 1440, height: 1100 } }, reporter: 'list' });
