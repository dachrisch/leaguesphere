import { fileURLToPath } from 'node:url';
import { defineConfig } from 'vitest/config';
import react from '@vitejs/plugin-react';

const outDir = fileURLToPath(
  new URL('../league_manager/static/league_manager/js', import.meta.url),
);

export default defineConfig({
  plugins: [react()],
  resolve: {
    // ls-i18n is a source `file:` package: keep its peer imports on this
    // app's copies instead of resolving them from the package's real path.
    dedupe: [
      'react',
      'react-dom',
      'i18next',
      'react-i18next',
      'i18next-browser-languagedetector',
    ],
  },
  build: {
    outDir,
    emptyOutDir: false,
    cssCodeSplit: true,
    rollupOptions: {
      input: fileURLToPath(new URL('./src/main.jsx', import.meta.url)),
      output: {
        format: 'iife',
        entryFileNames: 'chat_agent.js',
        chunkFileNames: 'chat_agent.js',
        assetFileNames: (assetInfo) =>
          assetInfo.name && assetInfo.name.endsWith('.css')
            ? 'chat_agent.css'
            : 'chat_agent.[ext]',
      },
    },
  },
  server: {
    proxy: {
      '/api': 'http://localhost:8000',
      '/accounts': 'http://localhost:8000',
    },
  },
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: ['./vitest.setup.js'],
    css: true,
    coverage: {
      provider: 'v8',
      reporter: ['text', 'json', 'lcov'],
      include: ['src/**/*.{js,jsx}'],
      exclude: ['src/main.jsx'],
    },
  },
});
