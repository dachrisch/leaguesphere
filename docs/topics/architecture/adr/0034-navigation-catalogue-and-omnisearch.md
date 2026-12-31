# [0034] Navigation catalogue and omnisearch

## Status

**Accepted 2026-12-23.** Part of the header redesign stack (option D).

## Context

The site header is a Bootstrap navbar whose dropdowns come from every app's
`menu.py` through `league_manager.utils.utils.get_menu_items(request)`. The
dropdowns work on desktop, but they have no "every area" overview, no search,
and the mobile bar only exposes the same collapsed desktop list. A redesign
replaces the navbar with a branded desktop bar, a full-screen mobile sheet,
and an omnisearch that groups pages, actions, search entities and account
entries.

Three header directions were considered:

- **Option A — compact navbar only:** keep the Bootstrap navbar shape and
  tighten its styling and spacing.
- **Option B — two-row tabs:** stack the menu sections as a second tab row
  below the brand bar.
- **Option D — brand bar + "Alle Bereiche" + omnisearch:** one slim desktop bar
  (mark/wordmark, an "Alle Bereiche" button opening a panel with every menu
  section as a column, an omnisearch field, live pill, help icon and account
  avatar) and a compact mobile bar whose hamburger opens a full-screen
  "Alle Bereiche" sheet with search, sections and account actions.

Both the "Alle Bereiche" panels and omnisearch need the same
permission-filtered menu content, and that content must not be copied into
new templates or client-side lists. Search also needs entities (teams,
gamedays) that are not menu entries.

## Decision

### Header direction: option D

Replace the Bootstrap navbar in `league_manager/templates/includes/site_header.html`
with the option D desktop bar and mobile bar. All brand tokens and fonts live in
`league_manager/static/league_manager/css/brand.css` (`--ls-navy`, `--ls-orange`,
`--ls-cream`, `--ls-coral`, `--ls-muted`, `--ls-line`, the display/body font
stacks) and the logo assets in `league_manager/static/league_manager/brand/`. The same
file restyles Bootstrap for the page content with these tokens; button roles are in
[UI Button Patterns](../../guides/ui-button-patterns.md).
Dark surfaces such as the navy header bar use `logo-ball-swoosh-on-dark.svg`
(the ball mark with its cream `#F3EEE2` outline so it stays visible on navy)
plus `logo-wordmark-light.svg`; light surfaces use the original
`logo-ball-swoosh.svg` mark plus `logo-wordmark-dark.svg`. Component styles
are added by the header lanes on top of those variables.

React apps keep their own header rather than embedding the Django template;
they adopt the same brand tokens and typography in their own header so the
surface looks consistent across the Django pages and the SPAs.

**Amended 2026-12-25 (Scorecard v2):** v2 still renders its bar in React, but
with the `ls-*` classes of the shared `site_header.css` and the sections from
`GET /api/nav/catalogue/`, so the look and the menu have one source. It does not
use the Django template, because the bar has to work from the offline shell and
log out through the app, which asks before it drops unsent entries. The menus
take their colours from `--ls-menu-*` variables: unset on the Django pages,
mapped to the light, dark and "Sonne" tokens in v2.

### One navigation catalogue

`league_manager/navigation.py` defines `build_nav_catalogue(request) ->
NavCatalogue` and is the single source for the desktop "Alle Bereiche" panel,
the mobile "Alle Bereiche" sheet and omnisearch. It is built from the existing
`get_menu_items(request)` call, so every app's own menu permission checks stay
the single source of truth; the catalogue does not re-query or duplicate those
rules.

The catalogue has two shapes:

- `sections`: ordered `{"key", "name", "items": [{"id", "label", "url",
  "static"}]}`. Sections follow the familiar navbar order — Spieltage,
  Ligatabelle, Offizielle, Team, Orga, Auswertungen — then any additional menu
  in discovery order. Dividers are dropped and empty sections are omitted.
- `entries`: a flat list for search, each `{"id", "kind": "page" | "account",
  "label", "section", "url", "keywords": [...]}` (later search lanes may add
  more entry kinds). Every menu item is a `page`. An authenticated user also
  gets `account` entries for "Meine Zugänge", "Rollen verwalten"/"Rollen
  beantragen" (`/access/people/`) and "Anfragen" when the access header is
  available, the language switch to the other enabled language via
  `set_language`, Hilfe (`help-index`) and Abmelden (`logout`, with
  `"method": "post"` so it stays a CSRF-protected form action). Guests get
  "Anmelden" in the account group instead of the signed-in-only entries.

Ids are stable semantic slugs — the section key plus the item's explicit key,
not the translated text — so they survive a language switch and can key search
state. `core.base_menu.MenuItem.create` accepts an optional `key` argument
returned in the menu item dict; every app's `menu.py` sets it to the item's
catalog key (for the dynamic league table rows: a stable
`league_table.menu.league.<slug>` key). `navigation.py` uses that key when
present; `_LABEL_KEYS` is only a fallback for legacy or mocked items without a
key, and its fallback id is derived from the translated label (so it is only
as stable as that label).

Building the catalogue calls `get_menu_items` once; `get_menu_items` is
memoized on the request so the existing `global_menu` context processor and
`nav_catalogue` share one menu build, and it adds no queries beyond what the
menus already do. It is exposed lazily by the `nav_catalogue` context
processor so pages that never render the header pay nothing. The access
header is likewise memoized on the request (`access.templatetags.access_header`),
so the header template and the catalogue share one computation instead of
calling `access_header` twice per render. The existing `global_menu` context
processor stays unchanged until the header switch.

### Search entities in v1

Omnisearch combines the catalogue entries with a small set of search entities:
teams and gamedays are queried through an API endpoint in v1. There is no new
search index or persisted search table. The API scopes results to the
request's permissions and returns entity hits that the client merges with the
catalogue groups (Seiten, Aktionen, Spieltage & Teams, Konto). No hits renders
"Keine Treffer für „q“" with a pointer to "Alle Bereiche".

### Translation

Every new user-facing string uses a gettext catalog key under the owning app
(ADR 0033), with German and English catalog entries.

## Rejected alternatives

- **Option B (two-row tabs):** consumes vertical space on every page, cannot
  scale past a handful of sections without horizontal overflow, and still
  needs a separate mobile pattern. It also leaves no room for omnisearch or
  the account group without becoming a second navbar.
- **Option A (compact navbar only):** restyling the existing dropdown navbar
  keeps the same discovery and mobile problems; long dropdowns and the account
  menu still do not fit the target layout, and it provides no single catalogue
  for search or "Alle Bereiche".
- **Hard-coding menu lists in templates or the frontend:** duplicates each
  app's permission-filtered menu logic and drifts as menus change. Building the
  catalogue from `get_menu_items` avoids a second source of truth.

## Consequences

- The "Alle Bereiche" panel, mobile sheet and omnisearch share one permission-
  filtered catalogue with stable ids; menu changes propagate automatically.
- The catalogue adds no query beyond the existing menu discovery; request-level
  memoization makes `global_menu`, `nav_catalogue` and the access header share
  one build per request, and pages that never render the header never build
  it.
- The header template and React app headers are restyled around shared brand
  variables; this ADR records the architecture, while the individual header
  lanes own their component markup and styles.
- Search entities remain a separate API-backed concern that can grow without
  changing the menu catalogue contract.
