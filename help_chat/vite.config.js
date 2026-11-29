import { defineConfig } from 'vitest/config';
import react from '@vitejs/plugin-react';

export default defineConfig({
  plugins: [react()],
  build: {
    outDir: '../league_manager/static/league_manager/js',
    emptyOutDir: false,
    rollupOptions: {
      input: 'src/main.jsx',
      output: {
        format: 'iife',
        entryFileNames: 'chat_agent.js',
        chunkFileNames: 'chat_agent.js',
        assetFileNames: 'chat_agent.[ext]',
        inlineDynamicImports: true,
      },
    },
  },
  test: {
    environment: 'jsdom',
  },
});
