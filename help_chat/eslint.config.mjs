// @ts-check

import eslint from '@eslint/js';
import reactHooks from 'eslint-plugin-react-hooks';
import globals from 'globals';

export default [
  {
    ...eslint.configs.recommended,
    files: ['**/*.{js,jsx}'],
    languageOptions: {
      ecmaVersion: 2022,
      sourceType: 'module',
      globals: { ...globals.browser, ...globals.node },
      parserOptions: { ecmaFeatures: { jsx: true } },
    },
    plugins: {
      'react-hooks': reactHooks,
    },
    rules: {
      'no-unused-vars': ['error', { argsIgnorePattern: '^_' }],
      // Phase 5 boundary rules (#2541): production source may not import
      // tests/testdata or another app's source.
      'no-restricted-imports': [
        'error',
        {
          patterns: [
            {
              group: ['**/__tests__/**', '**/testdata/**'],
              message:
                'Production code must not import tests or testdata (Phase 5 boundary).',
            },
            {
              group: ['../*/src/**', '../../*/src/**', '../../../*/src/**'],
              message:
                "Apps must not import another app's source (Phase 5 boundary).",
            },
          ],
        },
      ],
      ...reactHooks.configs.recommended.rules,
      // i18n guard (Phase 6.1): no raw JSX text containing a letter; every
      // user-facing string comes from t(). eslint-plugin-react does not
      // support ESLint 10 yet, so this is the core-selector equivalent of
      // react/jsx-no-literals. Brand names live as constants (ASSISTANT_NAME).
      'no-restricted-syntax': [
        'error',
        {
          selector: 'JSXText[value=/[A-Za-zÄÖÜäöüß]/]',
          message:
            'Wrap user-facing JSX text in t() (i18n guard, Phase 6.1).',
        },
      ],
    },
  },
];
