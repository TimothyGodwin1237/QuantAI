import { defineConfig } from 'vitest/config';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';
const proxy = {
  '/api': { target: 'http://127.0.0.1:3006' },
  '/ws': { target: 'ws://127.0.0.1:3006', ws: true },
};

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: { host: '127.0.0.1', port: 3005, strictPort: true, proxy },
  preview: { host: '127.0.0.1', port: 3005, strictPort: true, proxy },
  test: { include: ['tests/**/*.test.tsx'], environment: 'jsdom', setupFiles: ['./tests/setup.ts'], css: false },
  build: { rollupOptions: { output: { manualChunks: { charts: ['recharts'] } } } },
});
