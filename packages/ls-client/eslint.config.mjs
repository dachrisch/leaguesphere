// @ts-check

import eslint from '@eslint/js';
import tseslint from 'typescript-eslint';

export default [
  ...tseslint.config(eslint.configs.recommended, tseslint.configs.recommended),
  // Phase 5 boundary rules (#2541): package source may not import tests or
  // testdata, and may not use axios directly.
  {
    files: ['src/**/*.{ts,tsx,js,jsx,mts,cts,mjs,cjs}'],
    ignores: ['src/**/__tests__/**', 'src/**/testdata/**'],
    rules: {
      'no-restricted-imports': ['error', { patterns: [
        { group: ['**/__tests__/**', '**/testdata/**'], message: 'Production code must not import tests or testdata (Phase 5 boundary).' },
        { group: ['axios'], message: 'The package owns the transport; do not import axios (Phase 5 boundary).' },
      ] }],
    },
  },
];
