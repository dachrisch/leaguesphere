# scorecard/ — AGENTS.md

> Module guide. This folder is **hybrid**: a Django app *and* its React app live here together.
> For repo-wide commands, testing setup, and deployment policy see the [root AGENTS.md](../AGENTS.md).

> **Sunset:** legacy app, fixes only. `/scorecard/` redirects to [scorecard_v2](../scorecard_v2/AGENTS.md);
> this app is served at `/scorecard/v1/` until it is removed. See [the sunset doc](../docs/topics/features/legacy-app-sunset.md).

## Purpose
The **on-field scoring interface** used by officials/scorekeepers to record game results directly
from the sideline — touchdowns, points-after, penalties — usually on a tablet or phone.

## Role in the system
The **write path** for live game results. The React app captures scoring and pushes atomic updates
to the backend; results land in [gamedays](../gamedays/AGENTS.md) models and are then displayed by
[liveticker](../liveticker/AGENTS.md).

---

## Backend (Django) — thin
- **No `models.py`, no `api/`, no `service/`.** `views.py` is a single `TemplateView`
  (`ScorecardView`) that just **serves the React SPA**; `urls.py` routes `v1/` → `scorecard-v1-home`
  and redirects `''` (`scorecard-home`) to v2.
- Scoring reads/writes go through the [gamedays](../gamedays/AGENTS.md) API, not a local API here.

---

## Frontend (React — JavaScript, Redux)
- Entry: `src/index.jsx`. **Redux** state — `src/actions/`, `src/reducers/`, `src/store.js`
  (same pattern as liveticker; unlike the Context/hooks apps).
- `src/components/`, `src/trackEvent.ts` (one-line switch to the shared
  `ls-client` analytics helper; the original body is `trackEvent.legacy.ts`),
  `src/reportWebVitals.js`.
- Built with Vite (`vite.config.mjs`) into `static/`.

## Header (option D)

`src/components/layout/Navbar.jsx` is the app's own option D header (it is not
the Django site header template): a sticky navy `#16294B` bar with the on-dark
ball mark and light wordmark from `league_manager/brand/`, both brand colours
and asset paths kept in `src/brand.js`. The right block links to the global
search (`/?search=1`, no embedded omnisearch in this lane) and help
(`/help/`), shows the live pill when `gamesReducer` contains a running game
(status `Gestartet`/`1. Halbzeit`/`2. Halbzeit`, linking to `/liveticker/`),
and ends with the avatar account menu (`Meine Zugänge`, `Anfragen`,
`LanguageSelector`, `Abmelden`) or `Anmelden` for guests. The optional
`requestCount` prop renders the coral badge when the app has a count; the
current auth payload has none. Styles live in `static/scorecard/css/scorecard.css`
and user-facing strings in `src/i18n/locales/{de,en}/ui.json` under `navbar`.

---

## Conventions & gotchas
- Backend is intentionally thin — **don't add domain models/APIs here**; extend the gamedays API
  for new score data.
- Updates must be **atomic** to avoid data loss on flaky field connections — preserve that
  guarantee when changing the submit flow.
- Validate game rules at entry (client) but rely on gamedays for authoritative validation.

## Tests
```bash
cd leaguesphere/scorecard && npm run test:run # frontend (primary)
cd leaguesphere/scorecard && npm run eslint   # ZERO errors — CI blocks merge
```


## Verify

`npm run verify` runs `test:coverage`, eslint, typecheck/build where declared, and the
Phase 4 diff-scoped frontend branch gate for this app.

## CI scope (scoped CI)

Changes here run: **python-live backend shard (pytest scorecard/tests.py) + scorecard_js frontend job (npm --prefix scorecard/) + e2e.** Scoping details: [Scoped CI](../docs/topics/deployment/scoped-ci.md).

## i18n

- Frontend copy lives in `src/i18n/locales/{de,en}/<namespace>.json` (ls-i18n). German is
  the source language and the fallback; keep English filled and run
  `npm run i18n:check` (also part of `npm run verify`).
- Components read `t("ui:…")` from `useTranslation()`; tests keep the German default and
  an English test switches the language explicitly.
- Backend copy uses Django gettext with semantic keys in
  `locale/<language>/LC_MESSAGES/django.po`; update it with
  `python3 scripts/update_i18n_catalogs.py --app <app>`, never with `makemessages` by hand.
- Conventions: [ADR 0032](../docs/topics/architecture/adr/0032-i18n-strategy.md) and
  [ADR 0033](../docs/topics/architecture/adr/0033-i18n-catalog-keys.md).
