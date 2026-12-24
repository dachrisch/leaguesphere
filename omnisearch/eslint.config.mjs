// @ts-check

import eslint from '@eslint/js';
import tseslint from 'typescript-eslint';
import reactHooks from 'eslint-plugin-react-hooks';
import { noHandWrittenApiTypes } from '../packages/ls-client/eslint/apiTypes.mjs';

export default [
  ...tseslint.config(eslint.configs.recommended, tseslint.configs.recommended),
  {
    plugins: {
      'react-hooks': reactHooks,
    },
    rules: {
      // Phase 5 boundary rules (#2541): production source may not import
      // tests/testdata or another app's source; HTTP only via ls-client.
      'no-restricted-imports': ['error', { patterns: [
      { group: ['**/__tests__/**', '**/testdata/**'], message: 'Production code must not import tests or testdata (Phase 5 boundary).' },
      { group: ['../*/src/**', '../../*/src/**', '../../../*/src/**'], message: "Apps must not import another app's source (Phase 5 boundary)." },
      { group: ['axios'], message: 'Use packages/ls-client; axios only via the shared client (Phase 5 boundary).' },
      ] }],
      // i18n guard: no raw JSX text containing a letter; every user-facing
      // string comes from t() (catalogs under src/i18n/locales).
      'no-restricted-syntax': [
        'error',
        {
          selector: 'JSXText[value=/[A-Za-zÄÖÜäöüß]/]',
          message: 'Wrap user-facing JSX text in t() (i18n guard).',
        },
      ],
      ...reactHooks.configs.recommended.rules,
    },
  },
  // N5 gate G8 (#2730): no hand-written shape under a generated API type name.
  noHandWrittenApiTypes(),
];
