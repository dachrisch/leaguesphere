import { defineConfig } from 'vitest/config';

export default defineConfig({
  test: {
    environment: 'jsdom',
    globals: true,
    coverage: {
      provider: 'v8',
      reporter: ['text', 'json', 'html'],
      // The generated document is type-only input from openapi-typescript; the
      // freshness check owns it, not the coverage threshold.
      exclude: ['src/**/*.test.ts', 'src/generated/**'],
      // The package is new in Phase 4: every branch must be characterized.
      // App-wide thresholds are deliberately NOT set (they would fail on
      // untouched code); the diff-scoped gate handles changed app functions.
      thresholds: {
        branches: 100,
        functions: 100,
        lines: 100,
        statements: 100,
      },
    },
  },
});
