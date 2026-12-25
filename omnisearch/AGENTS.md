# omnisearch — header omnisearch widget

Frontend-only React/TypeScript/Vite app that renders the option D header's
omnisearch combobox and its mobile full-screen variant. It is built into Django
static assets (`league_manager/static/league_manager/js/omnisearch.js`, CSS
injected by the IIFE bundle) and mounted from
`league_manager/templates/includes/omnisearch_mount.html` (included by
`base.html`; the header renders the `<div id="ls-omnisearch"
data-endpoint="/api/nav/search/">` mount). There is no Django app here: the API
lives in `league_manager/navigation_api.py` and the navigation catalogue in
`league_manager/navigation.py`.

## Function

- Desktop (>= 1200 px): ARIA combobox (`role="combobox"` with `aria-expanded`,
  `aria-controls`, `aria-activedescendant`) replacing the no-JS fallback form,
  with a 560 px dropdown panel below the field. Results render the API groups
  (`Seiten`, `Aktionen`, `Spieltage & Teams`, `Konto`) as chips; API labels are
  rendered untouched.
- Mobile (< 1200 px): the same component fills the header's full-screen search
  sheet: input on top with `Abbrechen`, results below, 48 px rows and 16 px
  input text, and a shorter placeholder that fits next to `Abbrechen` at 360 px.
  `Abbrechen` triggers the header's `[data-search-close]` control.
- Focus: the field shows exactly one frame, its own 2 px border in orange; the
  input has no ring. `Abbrechen` draws its own keyboard ring and then the field
  border goes back to neutral. In forced-colors mode a 2 px `Highlight` outline
  replaces the border. The header's no-JS fallback field
  (`site_header.css`) follows the same rule.
- Typing debounces 150 ms, aborts stale requests, and shows a quiet loading
  state; errors read `Suche gerade nicht verfügbar`; no hits read
  `Keine Treffer für „q“` with a pointer to `Alle Bereiche`.
- Active option: a background plus a 3 px bar at the left edge, never a frame.
  A typed query preselects its first hit; with an empty query nothing is active
  (and `Enter` does nothing) until `↓` picks the first or `↑` the last entry.
  Closing forgets the choice, so an arrow key reopens on the first/last entry;
  the chosen entry scrolls into view. Mouse hover is a background only (`hover: hover`)
  and never moves the choice.
- Keyboard: `↑`/`↓` move (wrapping), `Enter` opens, `Esc` closes; `Ctrl/Cmd+K`
  and `/` focus and select the field from anywhere (ignored while typing in
  another input, textarea or contenteditable).
- `GET` items navigate normally. `method: "post"` items (Abmelden) build and
  submit a POST form with the page's CSRF token (`input[name="csrfmiddlewaretoken"]`,
  falling back to the `csrftoken` cookie).
- Empty query shows `Zuletzt besucht` from `localStorage`
  (`leaguesphere.omnisearch.recent`): the last five pages opened through search
  or internal navigation, stored as `{id, label, url, lang}` only. Missing or
  blocked storage is tolerated. `src/recent.ts` owns the rules, applied when
  writing and again when reading:
  - never remembered: language switch, sign-in/out, API, admin, static files,
    downloads/exports, one-off forms (`cancel`, `delete`, `transfer`, token
    links), pages about one person (`PERSON_PAGE`: player, official and user
    routes; add new ones there, the link text is a name), links
    with `target="_blank"` or `download`, links in `[data-language-switcher]`
    or `[data-account-menu]`. Put `data-no-recent` on any other link (or on a
    container) that is not a page to come back to.
  - labels are collapsed to one line; a label over 60 characters is ignored.
  - only entries of the page's `<html lang>` are offered, and never the page
    shown now (trailing slash ignored, query significant).
  - on load the stored list is rewritten without entries the rules forbid, and
    logout (form, link or search result) empties it.

## Key files

- `src/Omnisearch.tsx` — combobox, debounce/cancel effect, keyboard, recents,
  grouping and states.
- `src/api.ts` — `fetchNavSearch` through `packages/ls-client`
  (`createClient`), typed from the generated `NavSearchResponse` components.
- `src/recent.ts` — what counts as a recent page, and the bounded, guarded
  localStorage helpers.
- `src/csrf.ts` — token lookup and POST form submission.
- `src/i18n/config.ts`, `src/i18n/locales/{de,en}/ui.json` — copy comes from
  ls-i18n; the initial language follows the page's `<html lang>` (German
  fallback), and both catalogs stay in parity.
- `src/styles.css` — scoped `.ls-omni*` styles using the brand tokens
  (`--ls-navy`, `--ls-orange`, fonts) with the mobile media query.
- `src/__tests__/` — vitest + Testing Library (100 % statements/branches/lines/functions).
- `tests/e2e/test_omnisearch.py` — Playwright at 1280 and 390 against the Vite dev
  server with `/api/nav/search/` mocked through route interception; opt in with
  `OMNISEARCH_E2E=1` (otherwise skipped in a normal pytest run).
- `vite.config.ts` — IIFE build to `league_manager/static/league_manager/js/omnisearch.js`.
- `league_manager/templates/includes/omnisearch_mount.html` — script tag with
  `?v=` cache-buster.

## Build, test, lint

```bash
npm install
npm run test:run     # vitest + 100 % coverage thresholds
npm run typecheck
npm run eslint
npm run build        # commit the rebuilt static bundle (emptyOutDir: false)
npm run i18n:check
```

Run the browser e2e from the repo root (needs Playwright Chromium):

```bash
OMNISEARCH_E2E=1 uv run pytest omnisearch/tests/e2e/test_omnisearch.py --ds=test_settings -q
```

`npm run build` writes `emptyOutDir: false` into the shared static folder, so
never delete sibling bundles there.

## API contract and gotchas

- Only consume `/api/nav/search/` through `packages/ls-client`; do not call
  `fetch`/axios directly in the app. Generated types come from
  `components['schemas']['NavSearch*']` exported by `ls-client`.
- Do not translate or rewrite API labels/sublabels; only static widget copy
  lives in the ls-i18n catalogs (German source + English).
- The header's `site_header.js` moves the whole search surface into the mobile
  sheet; the widget never moves itself and keeps a single document-level
  keyboard listener.
- Keep the `?v=` cache-buster in `omnisearch_mount.html` in sync with the built
  bundle (CSS is injected from the same bundle).
- The mount `data-endpoint` owns the API URL; the bundle has a fallback
  `/api/nav/search/` only for a missing attribute.
