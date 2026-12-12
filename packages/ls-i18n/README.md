# ls-i18n

Shared source package for LeagueSphere frontend internationalization. Apps consume
it as a sibling `file:` dependency; it exports TypeScript directly from `src/index.ts`.

```json
{
  "dependencies": {
    "i18next": "27.2.11",
    "ls-i18n": "file:../packages/ls-i18n",
    "react-i18next": "18.0.3"
  }
}
```

## Setup

```ts
import { createI18n } from 'ls-i18n';

const i18n = await createI18n({ resources });
```

The shared namespace list is `common`, `ui`, `domain`, `validation`, `modal`,
and `error`. German is the fallback. Browser detection defaults to
`django_language` cookie, `i18nextLng` localStorage, then the browser language.
Apps that must preserve legacy detection can pass `detectionOrder`, and apps
with fewer catalogs can pass `namespaces`.

## Vite consumers

Because this source package is linked by a sibling `file:` dependency, Vite can
resolve its peer imports from the package's real path instead of the consuming
app. Consumers using Vite or Vitest must deduplicate the shared React and i18n
peers in both configs so they resolve to the app's installed copies:

```ts
resolve: {
  dedupe: [
    'react',
    'react-dom',
    'i18next',
    'react-i18next',
    'i18next-browser-languagedetector',
  ],
}
```

`writeLanguage()` persists the selected `de`/`en` value in the root-path
`django_language` cookie and `i18nextLng` localStorage, and syncs the document
`lang`. The exported `LanguageSelector` is hidden with `hidden`; it is not
rendered by any new app before Phase 5.

For the package's own tests, `testConfig({ resources, lng })` initializes at
German by default. `renderWithI18n` is an internal test helper and is not
exported from the production package root.

## Checks

```bash
npm --prefix packages/ls-i18n install
npm --prefix packages/ls-i18n run test:coverage  # 100% statements/branches/functions/lines
npm --prefix packages/ls-i18n run eslint
npm --prefix packages/ls-i18n run typecheck
```
