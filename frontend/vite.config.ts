import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';

const envProxyTarget = (
  globalThis as { process?: { env?: Record<string, string | undefined> } }
).process?.env?.VITE_PROXY_TARGET;
const apiTarget = envProxyTarget ?? 'http://127.0.0.1:8000';

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    host: '127.0.0.1',
    port: 5173,
    proxy: {
      '/api': {
        target: apiTarget,
        changeOrigin: false,
      },
      '/openapi.json': {
        target: apiTarget,
        changeOrigin: false,
      },
    },
  },
  preview: {
    host: '127.0.0.1',
    port: 4173,
    proxy: {
      '/api': {
        target: apiTarget,
        changeOrigin: false,
      },
      '/openapi.json': {
        target: apiTarget,
        changeOrigin: false,
      },
    },
  },
});
