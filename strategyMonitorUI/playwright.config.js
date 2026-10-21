import { defineConfig } from '@playwright/test';

export default defineConfig({
  testDir: './tests', timeout: 120000, workers: 1,
  use: { baseURL: 'http://127.0.0.1:3103', browserName: 'chromium', channel: 'msedge', headless: true },
  webServer: [
    { command: 'node -e "require(\'../strategyMonitorAPI/src/server\').createServer().listen(3102, \'127.0.0.1\')"',
      url: 'http://127.0.0.1:3102', timeout: 30000 },
    { command: 'npm run dev -- --host 127.0.0.1 --port 3103 --strictPort',
      url: 'http://127.0.0.1:3103', env: { VITE_API_ORIGIN: 'http://127.0.0.1:3102' }, timeout: 30000 },
  ],
});
