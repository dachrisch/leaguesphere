import eslint from "@eslint/js";
import globals from "globals";
import reactHooks from "eslint-plugin-react-hooks";
import tseslint from "typescript-eslint";
import { noHandWrittenApiTypes } from "../packages/ls-client/eslint/apiTypes.mjs";
import { withJsxLiteralGuard } from "../packages/ls-i18n/eslint/jsxLiteralGuard.mjs";

const tsFiles = ["src/v2/**/*.{ts,tsx}"];

export default [
    eslint.configs.recommended,
    {
        languageOptions: {
            globals: {
                ...globals.browser,
                ...globals.jest,
                process: 'readonly',
            },
            ecmaVersion: 2022, // top-level await in the i18n test config
            sourceType: "module",
            parserOptions: {
                ecmaFeatures: {
                    jsx: true,
                },
            },
        },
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
          ] }],            ...reactHooks.configs.recommended.rules,
            "linebreak-style": 0,
            "max-len": ["error", {
                code: 120,
                ignoreComments: true,
            }],
        },
    },
    ...tseslint.configs.recommended.map((config) => ({
        ...config,
        files: tsFiles,
    })),
    {
        files: tsFiles,
        plugins: {
            "react-hooks": reactHooks,
        },
        rules: {
            ...reactHooks.configs.recommended.rules,
            "linebreak-style": 0,
            "max-len": ["error", {
                code: 120,
                ignoreComments: true,
            }],
        },
    },
  // N5 gate G8 (#2730): no hand-written shape under a generated API type
  // name (ls-client api-types.ts); alias or narrow the generated type.

  withJsxLiteralGuard(noHandWrittenApiTypes()),
];
