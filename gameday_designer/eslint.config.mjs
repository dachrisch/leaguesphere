// @ts-check

import { readFileSync } from 'node:fs';
import eslint from '@eslint/js';
import tseslint from 'typescript-eslint';
import reactHooks from 'eslint-plugin-react-hooks'
import { noHandWrittenApiTypes } from '../packages/ls-client/eslint/apiTypes.mjs';
import { withJsxLiteralGuard } from '../packages/ls-i18n/eslint/jsxLiteralGuard.mjs';

// N4 gate G (#2729): components reach the API through injected hooks, never by
// importing src/api/* themselves (type-only imports are fine). Files that still
// do are listed in this data file; it may only shrink, and
// scripts/check_frontend_boundaries.py fails a stale or added entry.
const API_IMPORT_ALLOWLIST = readFileSync(new URL('./eslint.api-imports.allowlist.txt', import.meta.url), 'utf-8')
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter((line) => line && !line.startsWith('#'));

export default [
    ...tseslint.config(
            eslint.configs.recommended,
            tseslint.configs.recommended,
       ),
   {
      plugins: {
        "react-hooks": reactHooks,
      },

      rules: {
        // Phase 5 boundary rules (#2541): production source may not import
        // tests/testdata or another app's source; axios only via ls-client.
        'no-restricted-imports': ['error', { patterns: [
        { group: ['**/__tests__/**', '**/testdata/**'], message: 'Production code must not import tests or testdata (Phase 5 boundary).' },
        { group: ['../*/src/**', '../../*/src/**', '../../../*/src/**'], message: "Apps must not import another app's source (Phase 5 boundary)." },
        { group: ['axios'], message: 'Use packages/ls-client; axios only via the shared client (Phase 5 boundary).' },
        ] }],        ...reactHooks.configs.recommended.rules,
      },
   },
   {
      // N4 gate G (#2729): no **/api/* runtime imports inside src/components/**.
      files: ['src/components/**/*.{ts,tsx}'],
      ignores: ['**/__tests__/**', '**/*.test.{ts,tsx}', '**/*.spec.{ts,tsx}'],
      rules: {
        '@typescript-eslint/no-restricted-imports': ['error', { patterns: [
        { regex: '^(\\.\\./)+api(/.*)?$', allowTypeImports: true, message: 'Components must not import src/api/* directly; take the data and callbacks from a hook that receives the API by injection (N4 gate G).' },
        ] }],
      },
   },
   ...(API_IMPORT_ALLOWLIST.length ? [{
      // Grandfathered api/* importers (shrink-only data, see above).
      files: API_IMPORT_ALLOWLIST,
      rules: { '@typescript-eslint/no-restricted-imports': 'off' },
   }] : []),
  // N5 gate G8 (#2730): no hand-written shape under a generated API type
  // name (ls-client api-types.ts); alias or narrow the generated type.

  withJsxLiteralGuard(noHandWrittenApiTypes()),
];
