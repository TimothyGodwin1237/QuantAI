import { defineConfig } from 'vitest/config';
import react from '@vitejs/plugin-react';

const proxy = {
  '/api': { target: 'http://127.0.0.1:3008' },
  '/ws': { target: 'ws://127.0.0.1:3008', ws: true },
};
export default defineConfig({
  plugins: [react()],
  server: { host: '127.0.0.1', port: 3007, strictPort: true, proxy },
  preview: { host: '127.0.0.1', port: 3007, strictPort: true, proxy },
  test: { environment: 'jsdom', include: ['tests/**/*.test.tsx'], setupFiles: ['./tests/setup.ts'] },
});
