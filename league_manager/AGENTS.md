# league_manager/ — AGENTS.md

> Module guide. For repo-wide commands, testing setup, and deployment policy see the [root AGENTS.md](../AGENTS.md).

## Purpose
The Django **project package** — not a feature app. Holds global settings, the root URL
dispatcher, middleware, and site-wide templates. It is the **composition root**: it may import
every app, and **no app imports it** (the shared kernel lives in [`core/`](../core/__init__.py)). When an agent needs
"where is X configured" or "how is the site wired together," it starts here.

## Role in the system
Every other app is mounted from here. `INSTALLED_APPS`, DRF/Knox auth, database config,
static handling, and the top-level `urls.py` that includes each app's routes all live in this
package. Cross-cutting behavior (middleware, context processors, signals, sitemaps) is defined
here and applies globally.

## Key files
- `settings/` — environment-split config (`base`, `dev`, `prod`). Selected via the
  `league_manager` env var (e.g. `league_manager=dev`). **Add new settings to `base` unless
  they are env-specific.**
- `urls.py` — root URL dispatcher; `include()`s each app. Add a new app's routes here.
- `middleware/` — custom request/response middleware.
- `context_processors.py` — variables injected into every template; `nav_catalogue`
  exposes the shared navigation catalogue lazily. `get_menu_items` memoizes on the
  request, so the legacy `global_menu` and `nav_catalogue` share one menu build.
- `navigation.py` — the shared navigation catalogue (`build_nav_catalogue`) for the
  "Alle Bereiche" panel, mobile sheet and omnisearch, built from each app's
  `get_menu_items` with stable ids from each item's explicit `MenuItem` key,
  quick action entries (season/league pickers, create gameday under the Orga
  menu rule) and account entries.
- `navigation_api.py` — `GET /api/nav/catalogue/` (`NavCatalogueView`, the header
  menu for Scorecard v2) and `GET /api/nav/search/` (`NavSearchView`), the
  permission-filtered omnisearch API over the catalogue plus team/gameday
  entities. Session or Knox auth is optional (guests get public entries and
  published gamedays); drafts use the gameday list's `visible_to` rule and
  entities cost one query per type. Dedicated DRF throttle scope
  `nav_search` (60/min in settings). OpenAPI schema and ls-client types are
  generated from it.
- `templates/includes/site_header.html`, `includes/live_nav.html`,
  `includes/language_switcher.html` and `static/league_manager/css/site_header.css`,
  `static/league_manager/js/site_header.js` — the option D site header: navy
  desktop bar (60 px) with logo, "Alle Bereiche" panel, omnisearch mount/fallback
  and account menu, and a mobile bar (64 px) with a full-screen
  "Alle Bereiche" sheet and search sheet. Both panels render from
  `nav_catalogue.sections` (never `menu_items`). The omnisearch mount is
  `<div id="ls-omnisearch" data-endpoint="/api/nav/search/">`; the header include
  loads its own stylesheet/scripts since `base.html` only loads `brand.css`.
  Playwright coverage lives in `tests/e2e/` (`pytest league_manager/tests/e2e/
  --ds=test_settings`); screenshots go to `test-reports/header-e2e/`.
- `static/league_manager/brand/` and `static/league_manager/css/brand.css` — logo
  assets (including the on-dark ball mark) and the brand theme: `--ls-*` tokens,
  fonts and the central restyle of Bootstrap 5.3 (loaded by `templates/base.html`
  after Bootstrap, not on `?isExtern` embeds). Restyle there through the tokens and
  `--bs-*` variables instead of per page; new colours go in as a token pair with an
  entry in `tests/test_brand_theme.py` (contrast >= 4.5). Site header, omnisearch,
  liveticker v2 and the chat widget are not themed: keep the `:not(:where(...))`
  guards and the "Isolation" block. Button roles:
  [UI Button Patterns](../docs/topics/guides/ui-button-patterns.md); computed colours
  and phone sizes are covered by `tests/e2e/test_brand_theme.py`; Select2 fields
  (`static/league_manager/css/dal.css`) and phone button rows by `tests/e2e/test_form_pages.py`.
  Wide tables on phones: `table-entries` turns rows into entries, everything else gets a
  `table-responsive` wrapper; markup contract in
  [Tables on Phones](../docs/topics/guides/phone-tables.md), test pages in
  `tests/table_entries.py` (used by `tests/test_table_entries.py` and
  `tests/e2e/test_table_entries.py`).
- `constants.py` — shared constants. The menu base class is `core/base_menu.py`.
- `signals.py`, `sitemaps.py` — project-wide signal wiring and sitemap definitions.
- `utils/utils.py` — menu discovery for the context processor (memoized on the
  request so `global_menu` and `nav_catalogue` share one build). Helpers shared by apps
  (`etag`, `html`, `serializer_utils`, `url_service`, `base_menu`) live in `core/`; team
  permission helpers live in `gamedays/service/team_permission*.py`.
- `asgi.py` / `wsgi.py` — server entrypoints.

## Conventions & gotchas
- Choose the settings module via the `league_manager` env var; there is no single `settings.py`.
- New apps must be added to `INSTALLED_APPS` **and** wired into the root `urls.py`.
- Auth is **Knox token-based** (see [accounts](../accounts/AGENTS.md)); auth config lives in settings here.
- Put a helper every app needs into `core/` (no app imports there), not into this package:
  an app importing `league_manager` re-creates the import cycle the architecture scan removed
  (import-linter checks it).

## Tests
```bash
cd leaguesphere && pytest league_manager/tests
```


## CI scope (scoped CI)

Changes here run: **python-core (pytest league_manager/tests/) — settings/urls/middleware changes.** Scoping details: [Scoped CI](../docs/topics/deployment/scoped-ci.md).

## i18n

- Backend copy uses Django gettext with semantic keys; this app's catalog is
  `locale/<language>/LC_MESSAGES/django.po` (root `locale/` for `league_manager`).
  Update it with `python3 scripts/update_i18n_catalogs.py --app <app>` and never with
  `makemessages` by hand; CI checks it with
  `python3 scripts/update_i18n_catalogs.py --all --existing --check --no-compile`.
- The `de` msgstr is the exact text users see today, the `en` msgstr its translation;
  no empty or fuzzy entries. Conventions:
  [ADR 0033](../docs/topics/architecture/adr/0033-i18n-catalog-keys.md).
