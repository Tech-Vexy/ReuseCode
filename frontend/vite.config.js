import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import { resolve } from 'node:path';

export default defineConfig({
  plugins: [react()],
  base: '/assets/',
  build: {
    outDir: resolve(__dirname, '../reusecode/static'),
    emptyOutDir: true,
    assetsDir: '.',
    rollupOptions: {
      input: resolve(__dirname, 'index.html'),
      output: { manualChunks: { terminal: ['@xterm/xterm', '@xterm/addon-fit'] } },
    },
  },
});
