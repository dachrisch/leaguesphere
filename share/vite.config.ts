import { fileURLToPath } from 'node:url';
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig({
  plugins: [react()],
  resolve: {
    // ls-i18n is a file: symlink; its peer imports must resolve from this app.
    dedupe: [
      'react',
      'react-dom',
      'i18next',
      'react-i18next',
      'i18next-browser-languagedetector',
    ],
  },
  build: {
    outDir: 'static/share',
    emptyOutDir: true,
    rollupOptions: {
      input: {
        widget: fileURLToPath(new URL('./src/widget/main.tsx', import.meta.url)),
        generator: fileURLToPath(
          new URL('./src/generator/main.tsx', import.meta.url)
        ),
      },
      output: {
        entryFileNames: '[name].js',
        chunkFileNames: 'chunk-[name].js',
        assetFileNames: '[name].[ext]',
      },
    },
  },
  server: {
    proxy: {
      '/api': 'http://localhost:8000',
      '/media': 'http://localhost:8000',
    },
  },
});
