import { fileURLToPath } from 'node:url';
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// IIFE bundle injected into league_manager/static. Vite injects the imported
// CSS into the same file, so a page only needs the script tag.
export default defineConfig({
  plugins: [react()],
  resolve: {
    // ls-i18n / ls-client are file: symlinks; keep their peers on this app.
    dedupe: [
      'react',
      'react-dom',
      'i18next',
      'i18next-browser-languagedetector',
      'react-i18next',
    ],
  },
  build: {
    outDir: fileURLToPath(
      new URL('../league_manager/static/league_manager/js', import.meta.url)
    ),
    emptyOutDir: false,
    cssCodeSplit: true,
    rollupOptions: {
      input: fileURLToPath(new URL('./src/main.tsx', import.meta.url)),
      output: {
        format: 'iife',
        entryFileNames: 'omnisearch.js',
        chunkFileNames: 'omnisearch.js',
        assetFileNames: (assetInfo) =>
          assetInfo.name && assetInfo.name.endsWith('.css')
            ? 'omnisearch.css'
            : 'omnisearch.[ext]',
      },
    },
  },
  server: {
    proxy: {
      '/api': 'http://localhost:8000',
    },
  },
});
