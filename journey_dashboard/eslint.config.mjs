// @ts-check

import eslint from '@eslint/js';
import tseslint from 'typescript-eslint';
import reactHooks from 'eslint-plugin-react-hooks'
import { noHandWrittenApiTypes } from '../packages/ls-client/eslint/apiTypes.mjs';
import { withJsxLiteralGuard } from '../packages/ls-i18n/eslint/jsxLiteralGuard.mjs';

// Staff analytics screens still hard-code English copy (not migrated to
// ls-i18n yet). The JSX literal guard is enabled for the rest of the app; shrink
// this list as those screens are extracted.
const UNEXTRACTED_JSX_FILES = [
  "src/App.tsx",
  "src/components/AdoptionMetrics.tsx",
  "src/components/GameCreationStats.tsx",
  "src/components/GamedayFunnel.tsx",
  "src/components/LeagueAdoptionBreakdown.tsx",
  "src/components/OfficialsSelfServiceMetrics.tsx",
  "src/components/SummaryCards.tsx",
  "src/components/UserJourneys.tsx",
];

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
  // N5 gate G8 (#2730): no hand-written shape under a generated API type
  // name (ls-client api-types.ts); alias or narrow the generated type.

  withJsxLiteralGuard(noHandWrittenApiTypes(), UNEXTRACTED_JSX_FILES),
];
