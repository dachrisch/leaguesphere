# Header redesign — option D (2026-12-23)

## Problem

The site header was a Bootstrap dropdown navbar with no overview of every
area, no search, and a collapsed mobile menu that only repeated the desktop
list. React apps each carried their own ad-hoc chrome and colours, so the
product did not feel like one site across Django pages and the SPAs. The
public-surface golden bodies were also recorded before R0 (commit `1701d57`).
The header redesign changes the chrome on every server-rendered page, so the six
server-rendered HTML golden bodies must reflect the option D header; broader
stage-drift refreshes are kept out of this stack.

## Solution

Option D ships in stacked lanes:

- **L0 `feat/header-l0-foundation`** (#3329) — brand tokens/fonts and logo
  assets (`league_manager/static/league_manager/css/brand.css`,
  `static/league_manager/brand/`), optional `MenuItem.key` and memoized
  `get_menu_items`, and `league_manager/navigation.py` with
  `build_nav_catalogue(request)`.
- **A `feat/header-a-site-header`** (#3334) — the Django option D desktop bar
  (60 px) and mobile bar (56 px), "Alle Bereiche" panel/sheet, account menu
  and live pill in `league_manager/templates/includes/site_header.html`,
  `site_header.css`/`site_header.js`, plus Playwright e2e.
- **B `feat/header-b-nav-search`** (#3332) — `league_manager/navigation_api.py`
  with `GET /api/nav/search/` (`NavSearchView`), public-read permission model,
  `nav_search` throttle scope, and generated OpenAPI/ls-client types.
- **C `feat/header-c-omnisearch`** (#3340) — the React/Vite omnisearch widget
  in `omnisearch/` built into
  `league_manager/static/league_manager/js/omnisearch.js`, mounted by
  `includes/omnisearch_mount.html`: groups Seiten/Aktionen/Spieltage & Teams/
  Konto, recents, keyboard navigation and mobile search sheet support.
- **D React app headers** — option D brand bar in `gameday_designer` (#3345),
  `passcheck` (#3344), `scorecard_v2` (#3342) and `scorecard` (#3343), using
  the same tokens/assets and their own `ui.json` strings. Designer/Passcheck
  controls sit in a toolbar below the bar; scorecard_v2 adds a <600 px focus
  mode. Each SPA hands search off to `/?search=1`.
- **F `feat/header-f-qa`** (this lane) — six server-rendered HTML golden bodies
  recorded with the option D chrome and their `index.json` entries, the
  navigation feature doc, root `AGENTS.md` architecture paragraph and this
  history log. No application code was changed in this lane; the rest of the
  golden baseline is restored to `master` (`641e2cace39d`).

New user-facing strings use gettext catalog keys (ADR 0033) for Django and
the app's `ui.json` for React.

### Public golden bodies

Scope was reduced per the owner's decision: this lane keeps only the six
server-rendered HTML golden bodies that show the option D chrome:
`gameday-list-page.html`, the four `gameday-page_*.html` samples and
`league-table-page.html`. They were refreshed from the live stage
(`https://stage.leaguesphere.app`, v6.38.1; its `/health/version/` reports
`unknown`, so the stage refresh had `baked_sha: "unknown"`) and hand-transformed
for the desktop/mobile option D bars, "Alle Bereiche" panel/sheet, search
mount, `brand.css`/`site_header.css` links and omnisearch mount script.

Everything else in `scripts/equivalence/public_golden/bodies/` is restored to
`master` (`641e2cace39d`) exactly: the 11 JSON bodies (`gameday-list-api`,
`gameday-api`, `gameday-standings-api`, `liveticker-api`,
`snapshot-standings`, etc.) and the four `liveticker-page` HTML shells keep the
pre-R0 baseline bodies and hashes. `bodies/index.json` therefore matches
`master` except for the six HTML probe hashes (keeping master's `baked_sha`
`1701d57`); the same 34 probe paths/names remain, so coverage does not shrink.
The stage-drift refresh of the JSON bodies and liveticker shells moves to a
separate baseline-refresh PR with equivalence-owner review.

A replay against the current stage (still running the old header) reports the
known pre-R0 body drift in the restored bodies plus the expected HTML
header/chrome changes until the stack is deployed; the offline golden tests run
against the committed baseline. The separate baseline-refresh PR will accept
the stage drift and re-record the remaining bodies.

## Files changed

- `scripts/equivalence/public_golden/bodies/` — six re-recorded server-rendered
  HTML golden bodies and the matching `index.json` entries (34 probes
  preserved); all other baseline bodies are unchanged from `master`.
- `docs/topics/features/navigation/overview.md` (new) — desktop/mobile
  behaviour, catalogue and how an app adds a menu entry, omnisearch keyboard
  and recents, `/api/nav/search/` contract, React app headers and verification.
- `docs/topics/features/README.md` — link to the navigation feature doc.
- `AGENTS.md` — "Site header and omnisearch" paragraph under Architecture,
  linking the feature doc, `league_manager/AGENTS.md`, `omnisearch/AGENTS.md`
  and ADR 0034.
- `history/2026-12-23_header-option-d.md` — this record.

## Verification commands

Run in the lane F worktree unless noted:

```bash
python3 scripts/equivalence/public_golden/golden.py replay --url https://stage.leaguesphere.app
# offline golden tests:
uv run pytest scripts/equivalence/tests/test_public_golden.py --ds=test_settings
python3 scripts/check_scope_coverage.py
python3 scripts/check_app_boundaries.py --root .
python3 scripts/check_source_size_budget.py --base origin/master
python3 scripts/check_event_literals.py
uv run black .   # no Python changed; keeps the tree formatted
```

`golden.py replay` against the current stage (still running the old header)
reports the pre-existing pre-R0 drift in the restored bodies plus the expected
HTML header/chrome changes until the stack is deployed; the offline golden
tests run against the committed bodies.

Lane code (earlier PRs) was verified by their own test suites: Django header
and navigation tests (`league_manager/tests/test_site_header.py`,
`test_navigation.py`, `test_navigation_api.py`), Playwright header/omnisearch
e2e, and each React app's `npm run test:run` + `npm run eslint` + `npm run
verify`. The shared contract files (`schema/openapi.yaml`,
`packages/ls-client/src/generated/api.d.ts`) were generated with `--update`
in the API lane; this lane does not change them.

## Follow-ups

- **Liveticker app header** is a follow-up after #3331 (the existing
  `liveticker-gameday-header` work); it was not part of the React app header
  lanes.
- **Lane E (page toolbars)** is a separate follow-up: app-level controls
  outside the brand bar (designer toolbar, Passcheck Scorecard link, etc.)
  are not unified in this stack.
- **Golden baseline refresh** — the 11 JSON stage-drift refreshes and four
  `liveticker-page` HTML `lang` re-records move to a separate baseline-refresh
  PR with equivalence-owner review.
- The React app search icons point at `/?search=1`; the root view preserves
  the query and that URL opens the search on load (desktop field/panel or the
  mobile search sheet), stripping the flag afterwards (lane F QA follow-up,
  fixed in stack assembler round 3).
