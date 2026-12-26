# Scorecard v2: use the shared app bar, keep the theme choice

**Status:** implemented 2026-12-25 in one pull request; the check on stage is open. **Scope:** the bar
changes `scorecard_v2` only; the account menu additions (step 3) also change the
site header on every Django page. `scorecard` (v1, being sunset) and `passcheck` keep their headers.

## Goal

Scorecard v2 shows the same app bar as the Django pages (same look, "Alle
Bereiche", live pill, account entries). The theme choice **Auto / Hell / Dunkel /
Sonne**, which exists only in v2, keeps working exactly as it does now.

## Recommendation

**Share the header's stylesheet and menu data, not its Django template.** v2
keeps rendering the bar in React, but uses the `ls-*` classes from
`site_header.css` and reads the menu from the existing navigation catalogue.

| Option | Verdict |
|---|---|
| Include `site_header.html` in the v2 page | **No.** Offline, the service worker answers with the static `app-shell.html`, so the bar (back, sync badge, theme) would be missing exactly when it matters. Its logout is a plain form that skips v2's unsent-entries warning and device clean-up (`session/logout.ts`). It also needs the Bootstrap Icons CDN. |
| New shared React header package | **No.** With v2 as the only consumer it shares nothing, and adds a package to CI, Docker and dependency tooling. |
| **Shared stylesheet + catalogue API, React markup** | **Yes.** Works offline, one source for the look and the menu, and v2 keeps its own account menu. |

Remaining cost: the header markup exists twice (Django and React). A test that
compares the class names used by v2 with the stylesheet guards against drift.

## What stays v2's own

| Part | Where | Rule |
|---|---|---|
| Theme storage and logic | `src/theme.ts`, key `scorecard-v2-theme` | Unchanged. Saved choices on field devices stay valid. |
| Theme picker | `ThemeToggle` in the account menu | Unchanged, reachable on every screen, also offline and for Moodle-only referees. |
| Palettes | `src/styles/tokens.css` | Unchanged. |
| Logout | `session/logout.ts` | The only logout in the bar. |
| Sync badge, back button, title | `AppHeader` | Unchanged. |
| Phone focus mode (< 600 px) | `AppHeader` | Stays: back and title instead of the brand. |

**How the theme meets the shared bar:** the bar itself is navy in every theme, as
today (cream on navy is 12.5:1, so it also holds for "Sonne"). Menus that open
from it follow the theme. `site_header.css` hard-codes those as white, so step 2
turns them into variables that default to today's colours, and v2 maps them:

```css
/* scorecard_v2: same names in light, sun and dark */
.site-header {
  --ls-menu-bg: var(--panel);
  --ls-menu-fg: var(--fg);
  --ls-menu-muted: var(--muted);
  --ls-menu-line: var(--line);
  --ls-menu-hover: var(--fill-soft);
}
```

The Django pages do not get a theme choice.

## Account menu, on the site and in v2

The menu behind the avatar opens with who is signed in and a way home:

1. Username, and the email address below it (left out when the account has none).
   Plain text, not a link; long addresses wrap instead of widening the menu.
2. **Mein Bereich** (`/home/`).
3. Meine Zugänge and Anfragen, then on the site the league switcher, in v2 the
   theme choice.
4. Language and **Abmelden**; in v2 also the legal links.

"Mein Bereich" also stays first in "Alle Bereiche". A Moodle-only referee has no
Django account: v2 shows neither username, email nor "Mein Bereich" (`/home/`
requires a login), but keeps theme, language and **Abmelden**.

## Layout by width

| Width | v2 bar |
|---|---|
| < 600 px | Focus bar as today. Where there is no back button, its slot shows the "Alle Bereiche" button. |
| 600–1199 px | Shared mobile bar; title and back in the toolbar below. |
| ≥ 1200 px | Shared desktop bar; title and back in the toolbar below. |

Tracking shows no "Alle Bereiche" at any width, so one mis-tap during a game does
not leave the scorecard.

## Findings the work must handle

1. **The bar sits inside the narrow shell.** `AppHeader` is a child of
   `.app-shell` (560–760 px on most screens, `overflow: clip`). The desktop bar
   and its full-width panel do not fit there; the header has to move out.
2. **The logos are not available offline.** The worker precaches and serves only
   `/static/scorecard_v2/`; the header loads `/static/league_manager/brand/*`.
   This gap exists today at ≥ 600 px.
3. **The live pill never shows.** No screen passes `liveCount` to `AppHeader`.
4. **Large desktops are zoomed.** `body` uses `--ui-scale`, so the shared
   `100vh`/`100vw` sizes need v2 overrides divided by the scale.
5. **No API returns the menu sections.** `/api/nav/search/` returns search hits,
   capped at 10 per group.

## Steps

One stacked PR per step, tests first.

### 1. Pin today's behaviour

Tests only.

- The four theme choices are reachable from the header in focus and wide mode,
  persist under `scorecard-v2-theme`, and survive a reload (Playwright).
- The picker also works from the offline shell and without a loaded user.
- **Abmelden** in the header goes through `logout()` and asks when entries are
  unsent.

### 2. Make the shared menus themeable

`league_manager/static/league_manager/css/site_header.css`

- Replace the fixed colours of `.ls-panel*` and `.ls-account*` with the
  `--ls-menu-*` variables, falling back to the current values.
- Screenshots of the Django header before and after must be identical.

### 3. Username, email and "Mein Bereich" in the site's account menu

`league_manager/templates/includes/site_header.html`, `site_header.css`

- Add the two entries at the top of `#account-nav`, also when the access header
  returns nothing. Reuse the existing `league_manager.nav.my_area` string.
- Tests in `test_site_header.py`: both shown when signed in, no empty line without
  an email, values escaped, nothing for guests, no additional queries. Check that
  opening the menu now focuses "Mein Bereich", its first link.
- Independent of the v2 steps, so it can ship first.

### 4. Serve the menu catalogue

`league_manager/navigation_api.py`, `league_manager/urls.py`

- `GET /api/nav/catalogue/`: `sections` from `build_nav_catalogue(request)`, plus
  the access links and open-request count from the access header.
- Same access rules as `/api/nav/search/`: public read, filtered by session.
- Tests for guest, signed-in user and Moodle-only referee, with a query count
  that does not grow with the data. Regenerate the schema and `ls-client` types.

### 5. Move v2 onto the shared bar

`AppHeader.tsx`, `Screen.tsx`, `TrackingPanels.tsx`, `app.css`, both HTML shells,
`views.py`, `sw.js`

- Move the header out of `.app-shell` to full width; the content below keeps its
  width and remains the only scroll area.
- Use the `ls-*` classes; link `site_header.css` in
  `templates/scorecard_v2/index.html` and `app-shell.html`. Keep inline SVG icons
  (no icon CDN).
- Add `site_header.css` and the two logos to `PRECACHE_ASSETS`, and let the worker
  serve exactly those precached URLs, not all of `/static/league_manager/`.
  Adjust the prefix assertion in `test_pwa.py`.
- Map `--ls-menu-*` to the v2 tokens and add the `--ui-scale` overrides.
- Delete the `src/brand.ts` colours and the replaced `.appbar-*` rules.
- Add the class-name drift test, and map `site_header.css` to the `scorecard_v2`
  jobs in `.circleci/scope-mapping.txt`.

### 6. Add "Alle Bereiche", live pill and account entries

- Panel (≥ 1200 px) and sheet (below) from the catalogue, with the focus, Escape
  and outside-click behaviour of `site_header.js`. The sheet has no logout of its
  own; it uses v2's.
- Load the catalogue after the app has mounted and never block on it. Offline or
  on error the button stays and the menu says it is unavailable.
- Account menu: add the email, "Mein Bereich", Meine Zugänge and Anfragen with the
  count; theme, language, logout and legal links stay. `/accounts/auth/user/`
  already returns the email; only the `CurrentUser` type in `ls-client` leaves it
  out, so add it there. The response is stored for offline use and
  `clearLocalData()` removes it on logout; pin that with a test.
- Live pill from `/liveticker/status/`, refreshed every 60 s while visible,
  hidden offline.
- Search keeps linking to `/?search=1`. Embedding omnisearch is a follow-up.
- New strings in both `ui.json` catalogs.

### 7. Update the docs

ADR 0034 ("React apps keep their own header"), the navigation overview, the v2
overview (still describes a steel bar) and `scorecard_v2/AGENTS.md`.

## Done when

- At 360, 768, 1280 and 2560 px, in light, dark and sun, the bar matches the
  Django header (below 600 px: the focus bar) and every opened menu is readable
  (text ≥ 4.5:1).
- A theme saved before the update is still active after it.
- The account menu shows username, email and "Mein Bereich" on a Django page and
  in v2.
- With the network off and a reload: styled bar, logos, back, sync badge and theme
  picker all work.
- The tracking screen loses no height on phones (`test_scorecard_v2_layout.py`).
- `npm run verify`, `pytest scorecard_v2 league_manager` and
  `scripts/run_scorecard_scenarios.sh` pass, then a check on stage with a phone.

## Decision

**Tracking hides "Alle Bereiche"**, to avoid leaving a running game by accident.
It is one prop (`inGame` in `TrackingPanels.tsx`) if that should change.

## As built

- On a phone the live pill appears only for running games, and not at all while a
  game is recorded: the title needs the width.
- The header no longer scrolls away on short phones, where the tracking screen
  scrolls as a whole; back and the sync state stay in view.
- Class names and menu colours are checked by
  `scorecard_v2/tests/test_shared_app_bar.py`.
