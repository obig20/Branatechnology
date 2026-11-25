import { defineConfig } from 'vite';

const backendTarget = process.env.VITE_PROXY_TARGET || 'http://127.0.0.1:8000';

const apiProxy = {
  '/api': {
    target: backendTarget,
    changeOrigin: true,
  },
  '/confirm-balance': {
    target: backendTarget,
    changeOrigin: true,
  },
  '/health': {
    target: backendTarget,
    changeOrigin: true,
  },
};

export default defineConfig({
  server: {
    host: '0.0.0.0',
    port: 8080,
    proxy: apiProxy,
  },
  preview: {
    host: '0.0.0.0',
    port: 8080,
    proxy: apiProxy,
  },
});
