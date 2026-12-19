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

### TypeScript consumers

TypeScript needs the same treatment as Vite, in `tsconfig.json`. `tsc`
follows the `file:` symlink to the package's real path
(`packages/ls-i18n/src/`), so peer imports (`i18next`, `react-i18next`,
`react` including `react/jsx-runtime`) are looked up upward from there —
where no `node_modules` is installed when only the consuming app ran
`npm ci` — and fail with TS2307. Set `preserveSymlinks` so resolution
stays under the consuming app's `node_modules/ls-i18n/` and the peers
resolve to the app's installed copies. Copy both this and the dedupe
block above; neither alone covers the other tool:

```jsonc
{
  "compilerOptions": {
    "preserveSymlinks": true
  }
}
```

Do not enumerate the peers with `paths` instead: the list would have to
be kept in sync with the dedupe list (including subpaths such as
`react/jsx-runtime`) whenever a peer changes, mapping `react` to
`node_modules/react` bypasses `@types/react` (react ships no types of
its own), and `baseUrl` is deprecated in TypeScript 6. One flag covers
every current and future peer without drift.

`writeLanguage()` persists the selected `de`/`en` value in the root-path
`django_language` cookie and `i18nextLng` localStorage, and syncs the document
`lang`. The exported `LanguageSelector` is hidden with `hidden`; since Phase 5.1
it is rendered in the passcheck navigation bar and the scorecard_v2 account menu
(their catalogs carry the `label.*` keys).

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
