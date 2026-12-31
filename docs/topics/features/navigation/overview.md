# Navigation and site header (option D)

The option D header replaces the old Bootstrap navbar with one slim navy
brand bar on every Django-rendered page and a shared permission-filtered
navigation catalogue behind the "Alle Bereiche" panels and omnisearch. The
decision record is [ADR 0034](../../architecture/adr/0034-navigation-catalogue-and-omnisearch.md);
module-level details live in [league_manager/AGENTS.md](../../../../league_manager/AGENTS.md)
and [omnisearch/AGENTS.md](../../../../omnisearch/AGENTS.md).

## Why

The old dropdown navbar had no overview of every area, no search, and on
phones it only exposed the same collapsed list. Option D gives the site:

- one **brand bar** that stays recognisable across Django pages and React apps
  (navy `#16294B`, orange `#FF8A00` accent/focus ring/live dot/avatar, cream
  `#F3EEE2` on navy, coral `#E4572E` badge; Archivo 800 headings, Inter body),
- one **"Alle Bereiche"** surface built from every app's existing menu and
  permission checks, on desktop as a panel and on phones as a full-screen sheet,
- **omnisearch** over the menu catalogue, quick actions, published/visible
  gamedays and teams, and the user's account entries,
- a **live pill** that surfaces live games from the same status service as the
  gameday list.

Brand assets live in `league_manager/static/league_manager/brand/`
(`logo-ball-swoosh-on-dark.svg` for navy surfaces,
`logo-wordmark-light.svg` on dark, `logo-ball-swoosh.svg` and
`logo-wordmark-dark.svg` on light) and tokens/fonts in
`league_manager/static/league_manager/css/brand.css`. The header styles and
behaviour are `league_manager/static/league_manager/css/site_header.css` and
`league_manager/static/league_manager/js/site_header.js`; `live_nav.js`
refreshes the pill from `/liveticker/status/`.

## Desktop and mobile behaviour

**Desktop (≥ 1200 px, 60 px bar)** — `league_manager/templates/includes/site_header.html`:

- the ball mark (on-dark variant) and light wordmark link home (`/gamedays/`);
- **Alle Bereiche** opens a panel with every section as a column, with
  "Mein Bereich" first;
- the omnisearch field shows the hint `Strg K` and has a no-JS fallback form
  that searches the help index until the React widget mounts;
- the live pill is hidden while the ticker is idle and shows the live count
  (`Live · N`); `/liveticker/status/` is polled every 60 s while the tab is
  visible;
- the help icon links to `/help/` (`aria-label="Hilfe"`);
- signed-in users get an avatar with initials and, when the access header has
  an open-request count, a coral badge and an account menu (username and email, Mein Bereich, Meine Zugänge,
  Rollen verwalten (or Rollen beantragen for requesters) opening
  `/access/people/`, Anfragen where the requests hub applies, language DE/EN,
  Abmelden; the league switcher also lives here when `AUTHZ_CONTEXT` is on).
  Guests see **Anmelden** instead. The roles page manages the scopes the actor
  can administer and is the only place to file an access request for the
  scopes the actor may ask for; `/access/my/` shows the actor's own roles and
  requests (with withdraw) and has no request form. The Anfragen count is the
  total of open access requests, open player transfers and open player change
  requests the actor may act on; the entry opens the requests hub at
  `/requests/` (the old `/access/inbox/` redirects there), whose cards show
  the three counts and link to the roster inboxes (`/roster/transfer/list/`,
  `/roster/player-change-request/list/`). An account with only one league
  gets that league as the active one implicitly (the switcher stays hidden
  because there is nothing to choose), so its league-scoped menu entries and
  object-less pages work without choosing a league first.

**Mobile (< 1200 px, 64 px bar, 48 px controls)**:

- the hamburger opens the full-screen **Alle Bereiche** sheet: search field,
  "Mein Bereich", an accordion per catalogue section, and a footer with the
  language switcher (DE/EN), Hilfe, and Abmelden (or Anmelden for guests);
- the brand is the ball mark + wordmark; both grow with the viewport up to
  430 px, and when space is short the wordmark shrinks, then disappears;
- the search icon opens the full-screen search sheet, moving the same
  omnisearch widget into it (the desktop slot gets it back when the sheet
  closes);
- the live pill shows the dot and count (`● N`, word hidden by CSS);
- the avatar/account menu or **Anmelden** mirrors the desktop bar.

`site_header.js` handles panel/sheet/account open/close, focus return, focus
trapping in the mobile sheets, scroll lock, Escape, outside click, and
`Ctrl/Cmd+K` (on desktop it focuses the omnisearch field; on mobile it opens
the search sheet). It also closes overlays when crossing the 1200 px
breakpoint.

## Navigation catalogue

`league_manager/navigation.py::build_nav_catalogue(request)` is the single
source for the desktop panel, the mobile sheet and omnisearch. It is built
from `get_menu_items(request)` — the same per-app menus the old navbar used —
so each app's own permission rules stay authoritative. The menu discovery and
the context processor result are memoized on the request, so the global menu,
`nav_catalogue` and the header share one build and add no queries beyond the
existing menus.

The catalogue has two views:

- `sections`: ordered columns (`key`, translated `name`, `items` with stable
  `id`, `label`, `url`, `static`). Sections follow the familiar order —
  Spieltage, Ligatabelle, Offizielle, Team, Orga, Auswertungen — then any new
  section in discovery order. Dividers are dropped and empty sections omitted.
- `entries`: flat search entries (`id`, `kind`, `label`, `section`, `url`,
  `keywords`) for every menu page plus quick `action` entries (Saison wechseln,
  Liga wählen, Neuen Spieltag anlegen when the request may create gamedays)
  and `account` entries (Sprache wechseln for the other enabled language,
  Hilfe, Anmelden/Abmelden and, when signed in and available, Meine Zugänge,
  Rollen verwalten/Rollen beantragen and Anfragen). Abmelden carries
  `"method": "post"`.

### Adding an entry from an app

**Every entry shown in "Alle Bereiche" and omnisearch comes from an app's
existing `menu.py`.** There is no second list to update:

1. Add a `MenuItem.create(name=..., url=..., key="<app>.menu.<snake_case_name>")`
   to the menu class returned by the app's `get_menu_items(request)` (keys are
   the gettext catalog keys from ADR 0033).
2. Keep permission checks in that `get_menu_items` (or `menu_can`), not in a
   template or header JS.
3. A new entry appears in the panel, the mobile accordion and omnisearch
   automatically. Its stable id comes from the section key plus the explicit
   `key`; without a `key`, `navigation.py` falls back to a slug of the
   translated label (so always set `key` for new items).

Optional dividers (`MenuDivider.create()`) still group items in legacy
consumers; the catalogue drops them. To add a quick action or account entry,
extend `_action_entries`/`_account_entries` in `league_manager/navigation.py`.

## Omnisearch widget

The widget is the React/Vite app in [`omnisearch/`](../../../../omnisearch/AGENTS.md),
built to `league_manager/static/league_manager/js/omnisearch.js` and loaded by
`league_manager/templates/includes/omnisearch_mount.html` on every base page.
`site_header.js` moves its surface between the desktop slot and the mobile
search sheet; the widget keeps a single document-level keyboard listener and
reads the API URL from `data-endpoint="/api/nav/search/"`.

- Typing debounces 150 ms, cancels stale requests, and renders grouped results:
  **Seiten** (`label · section`), **Aktionen**, **Spieltage & Teams**, and
  **Konto**. API labels and sublabels are rendered untouched.
- An empty query shows **Zuletzt besucht** from `localStorage`
  (`leaguesphere.omnisearch.recent`): the last five real pages in the current
  page language, without the page shown now. Language switch, sign-in, account
  menu, admin, downloads, one-off forms and pages about one person are never
  remembered, and logout empties the list; mark other
  such links with `data-no-recent`.
- No hits renders `Keine Treffer für „q“` with the hint to use
  "Alle Bereiche"; API errors render `Suche gerade nicht verfügbar`.
- A typed query preselects its first hit; an empty query preselects nothing, so
  `Enter` does nothing until an arrow key picks an entry (`↓` first, `↑` last).
- Keyboard: `↑`/`↓` move (wrapping), `Enter` opens, `Esc` closes, and
  `Ctrl/Cmd+K` or `/` focus/select the field from anywhere (except while typing
  in another input/textarea/contenteditable). On mobile, `Ctrl/Cmd+K` opens the
  search sheet; `Abbrechen` closes it back to the header.
- `GET` items navigate normally and pages/entities are remembered as recents.
  `method: "post"` items (Abmelden) build and submit a CSRF-protected form
  using the page's `csrfmiddlewaretoken` (falling back to the `csrftoken`
  cookie).

No-JS browsers get the header's fallback `<form>` (GET to `/help/`); once the
bundle mounts it removes that form so there is only one search field in the
mobile sheet.

## Search API contract

`GET /api/nav/search/` — `NavSearchView` in `league_manager/navigation_api.py`.

- **Public read**, `GET`/`HEAD`/`OPTIONS` only; optional session or Knox
  authentication. Guests receive public navigation entries and published
  gamedays/teams/clubs. Authenticated callers get their permission-filtered menu
  entries (via the catalogue) and the gamedays the gameday list shows them,
  including drafts they may see. It never returns player data.
- Query parameters: `q` (case-insensitive substring, trimmed) and `limit`
  (items per group, default 5, capped at 10; invalid/zero falls back to 5).
  Entity searches run only when `len(q) >= 2`.
- Response shape (`NavSearchResponse`):
  ```json
  {
    "query": "dragons",
    "groups": [
      {"key": "pages", "label": "Seiten", "items": [...]},
      {"key": "actions", "label": "Aktionen", "items": [...]},
      {"key": "entities", "label": "Spieltage & Teams", "items": [...]},
      {"key": "account", "label": "Konto", "items": [...]}
    ],
    "total": 4
  }
  ```
  Each item is `{id, kind, label, sublabel, url, method}` with `kind` one of
  `page|action|club|team|gameday|account` and `method` `get|post`. Group keys are
  always returned in `pages, actions, entities, account` order (empty groups
  may be present; the widget hides them). Labels are localized in the active
  language.
- Cost: catalogue groups reuse the memoized menu build; club, team and gameday
  entities add one query per type and no query at all under the 2-character
  minimum.
- Throttling: DRF scoped rate `nav_search` (`60/min`) independent of the
  anonymous page throttle, because the header searches on every page.
- The contract is generated into `schema/openapi.yaml` and
  `packages/ls-client/src/generated/api.d.ts` (`NavSearch*`). Frontend code
  consumes only the `ls-client` types; regenerate with `--update` (see root
  AGENTS.md 8i).

## Catalogue API contract

`GET /api/nav/catalogue/` — `NavCatalogueView` in `league_manager/navigation_api.py`,
for a header Django does not render. Same access rules and throttle as the search:
a guest (also a referee signed in only through Moodle) gets the public sections, a
session or Knox user what their own header shows.

```json
{
  "sections": [{"key": "spieltage", "name": "Spieltage", "items": [
    {"id": "…", "label": "Übersicht", "url": "/gamedays/", "static": false}]}],
  "access": {"my_url": "…", "inbox_url": null, "open_requests": 0}
}
```

`access` is `null` when the header shows no access links.

## React app headers

The standalone SPAs do not extend `base.html`; the option D lane gave each its own
brand bar using the same tokens/assets and strings in its own `ui.json`
catalog. They do not embed omnisearch — their search icon hands off to the
site's search entry point (`/?search=1`); that URL opens the search on load
(focusing the desktop field or opening the mobile search sheet) and then
strips `search=1` from the address bar.

| App | Header file | Notes |
|---|---|---|
| `passcheck` | `src/components/NavigationBar.tsx` + `static/passcheck/css/passcheck.css` | brand bar, search `/?search=1`, help `/help/`, live pill resolved from `/liveticker/status/`, account menu (Meine Zugänge, Anfragen, Sprache, Abmelden) or Anmelden; Scorecard link + guest language selector in the toolbar below. |
| `scorecard` | `src/components/layout/Navbar.jsx` + `static/scorecard/css/scorecard.css` | brand bar, search `/?search=1`, help `/help/`, live pill derived from running games in `gamesReducer` (status `Gestartet`/`1. Halbzeit`/`2. Halbzeit`), avatar menu (Meine Zugänge, Anfragen, `LanguageSelector`, Abmelden) or Anmelden; optional `requestCount` badge. |
| `scorecard_v2` | `src/components/AppHeader.tsx`, `AllAreas.tsx`, `AccountMenu.tsx` + the shared `site_header.css` | the site's own bar in React (see below), plus back, screen title, sync badge and the theme choice. |

### Scorecard v2 on the shared bar

`scorecard_v2` links `site_header.css` before its own styles and renders the same
`ls-*` classes: the desktop bar from 1200 px, the mobile bar below, and under
600 px a focus bar with back and the screen title instead of the brand.

- **Menu:** "Alle Bereiche" and the access links come from
  `GET /api/nav/catalogue/`; the live pill from `/liveticker/status/`. Without a
  network the menu says so and the pill is hidden. While a game is recorded there
  is no "Alle Bereiche".
- **Theme:** the bar is navy in every theme; the panel and the account menu use
  `--ls-menu-bg`, `-fg`, `-muted`, `-line` and `-hover`, which v2 maps to its
  light, dark and "Sonne" tokens. A new colour in those menus must go through
  such a variable.
- **Offline:** the stylesheet and the two logos are in `PRECACHE_ASSETS`
  (`scorecard_v2/views.py`).
- **Drift:** `scorecard_v2/tests/test_shared_app_bar.py` fails when a class or a
  menu variable exists on one side only.

Apps mounted inside a `base.html` page (`gameday_designer`, `journey_dashboard`,
liveticker v2, the share generator) already have the site header and must not
render a brand bar of their own; `league_manager/tests/test_single_app_bar.py`
guards this. The designer keeps only its toolbar below the header, and the
header's language switcher returns to the URL shown when it is clicked.

Brand tokens/paths live in `src/brand.ts` (passcheck; only the logo paths in
scorecard_v2) or `src/brand.js` (scorecard) and stay in step with `brand.css` and ADR 0034. The liveticker app
is a follow-up after #3331; lane E (page toolbars outside the header) is a
separate follow-up.

## Verification

```bash
uv run pytest league_manager/tests/test_site_header.py \
  league_manager/tests/test_navigation.py \
  league_manager/tests/test_navigation_api.py --ds=test_settings
uv run pytest league_manager/tests/e2e/test_site_header.py --ds=test_settings
npm --prefix omnisearch run test:run
OMNISEARCH_E2E=1 uv run pytest omnisearch/tests/e2e/test_omnisearch.py --ds=test_settings
```

Public-surface golden bodies in `scripts/equivalence/public_golden/` are
retired (see its README): the recorded bodies were deleted after the RBAC
rollout guard was complete. The recorder/replayer and offline tests remain in
place if a baseline is needed again.
