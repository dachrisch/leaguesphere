# passcheck/ — AGENTS.md

> Module guide. This folder is **hybrid**: a Django app *and* its React app live here together.
> For repo-wide commands, testing setup, and deployment policy see the [root AGENTS.md](../AGENTS.md).

## Purpose
**Player eligibility verification ("passcheck")** on gamedays — digital player-list checks that
enforce relegation rules, gameday participation limits, and transfer constraints before a player
may play.

## Role in the system
Owns **eligibility verification**: `PasscheckVerification`, `EligibilityRule`, `TeamRelationship`,
the rules engine and the on-site React app.

The roster **data** belongs to [roster](../roster/AGENTS.md): verification reads it through
`core.roster_port` (registered by `RosterConfig.ready()`), never by import — the two apps are
siblings in `.importlinter`. This app has **no roster tables**: they lived here until the R2
cutover, were frozen during the alpha, and were dropped in Phase C (2026-12-13, owner sign-off;
see [cutover](../docs/topics/features/roster-management/cutover.md)).

---

## Backend (Django)

### Key models (`models.py`)
`PasscheckVerification` (+ `EmptyPasscheckVerification` null-object), `TeamRelationship`,
`EligibilityRule` — passcheck's own data. Roster models (`Player`, `Playerlist`, …) do not exist
here any more; see `roster.models`. `TeamRelationship.lower_teams` (Phase 11) records the direct
`additional_teams` that are lower teams of the Verein; the subset invariant is enforced by
`access/league_admin.TeamRelationshipAdmin` and `club_groups` never reads it.
`Team.club` (gamedays) is the Verein source of truth `club_groups` reads and explicitly
ignores SG memberships (#3243: an SG team is always its own group, member clubs stay
separate); a relationship's partner teams must belong to its team's club — for an SG
team, to one of its member clubs — checked by the league-admin guard and by
`TeamRelationshipAdminForm` in `passcheck/admin.py` (there is no model-level `clean()`).

### Service layer (`service/`)
- `eligibility_validation.py` — **the core rules engine**; change eligibility logic here.
- `passcheck_service.py` — verification orchestration. `_roster_rows` reads
  `core.roster_port`; an unwired port raises `RosterPortNotRegistered` (there is no fallback to
  serve any more). `_active_bans` asks the same port for the roster players' bans on the
  gameday date; the serializers turn a ban into the row's `validationError` and `isBanned`
  **before** the eligibility validator (and its youth/female exemption path) runs, and the PUT
  is refused with a 400 when a submitted player is banned (`BannedPlayerSelected` from the
  port's write guard).
- `roster_authz.py` — `passcheck_run_allowed` (the roster side moved to `roster.service`).
- `request_api_service.py` — external calls.

### API & routes
- `api/` (`views.py`, `serializers.py`, `urls.py`) — the verification API the React app calls.
- `urls.py`: the app home, the team picker and the "no team" page. The old
  `/passcheck/team|player/…` management paths are **gone** (Phase C removed the R2 redirects).

---

## Frontend (React — TypeScript)
- Entry: `src/index.tsx` → `src/App.tsx`. TypeScript + **Context/hooks** state
  (`src/context/`, `src/hooks/`) — no Redux.
- `src/components/`, `src/common/`, `src/utils/`, `src/trackEvent.ts` (one-line
  switch to the shared `ls-client` analytics helper; `trackEvent.legacy.ts`
  keeps the original body).
- `src/components/NavigationBar.tsx` renders the Option D navy header (60 px
  desktop / 64 px mobile, same sizes as the site header): the on-dark ball mark + light wordmark link home,
  the search button links to `/?search=1`, the help button to `/help/`, the
  live pill resolves `/liveticker/status/`, and the avatar menu (or "Anmelden"
  for guests) resolves `/accounts/auth/user/`. App controls (the Scorecard
  link and the guest language selector) sit in the toolbar below the bar; the
  brand tokens and assets live in `src/brand.ts` and the header styles in
  `static/passcheck/css/passcheck.css`. The component accepts `user` / `live`
  props for tests and otherwise loads them itself.
- Look: `templates/passcheck/index.html` does not extend `base.html`, so it links the
  shared theme (`league_manager/css/brand.css`) itself, after Bootstrap and before
  `passcheck.css`. Keep `passcheck.css` to the header and layout; button and status colours
  come from the theme ([button roles](../docs/topics/guides/ui-button-patterns.md)). The game
  list (`GameCard.tsx`) says "Geprüft"/"Offen" in a badge, because button colour no longer
  tells the two apart.
- Built with Vite (`vite.config.mts`) into `static/` for Django `collectstatic`.

---

## Conventions & gotchas
- Access is **strictly permissioned** — only authorized personnel may run checks; keep auth
  guards intact on new endpoints/screens.
- **Never import `roster`** here (and `roster` never imports this app): read roster data through
  `core.roster_port`, write participation through `roster_port.set_gameday_selection`.
  `lint-imports` blocks the import; `roster/tests/test_contract.py` fails if a former roster model
  is named outside `roster/`.
- A league needs exactly one `EligibilityRule` that is eligible in itself. Without one, or with two,
  the roster GET answers 409 and names the league (`EligibilityNotConfigured`). The
  `eligibility_rule_gaps` hook applies the same rule, so season setup and the gameday page warn early.
- Eligibility is rules-driven via `EligibilityRule` + `eligibility_validation.py`; don't inline
  rule checks in views or components.
- `Empty*` classes are null-objects — return them instead of `None`.

## Tests
```bash
cd leaguesphere && pytest passcheck          # backend (needs LXC test DB)
cd leaguesphere/passcheck && npm run test:run # frontend
cd leaguesphere/passcheck && npm run eslint   # ZERO errors — CI blocks merge
```


## Verify

`npm run verify` runs `test:coverage`, eslint, typecheck/build where declared, and the
Phase 4 diff-scoped frontend branch gate for this app.

## CI scope (scoped CI)

Changes here run: **python-designer backend shard (pytest passcheck/tests/) + passcheck_js frontend job (npm --prefix passcheck/).** Scoping details: [Scoped CI](../docs/topics/deployment/scoped-ci.md).

## i18n

- Backend catalog: `locale/<language>/LC_MESSAGES/django.po`. Update it with
  `python3 scripts/update_i18n_catalogs.py --app <app>`, never with `makemessages` by hand.
- Frontend catalogs: `src/i18n/locales/{de,en}/ui.json`. German is the source language and
  the fallback; English is filled alongside it and parity is checked with
  `npm run i18n:check`. Extract new keys with `npm run i18n:extract`.
- Components read `t("ui:…")` from `useTranslation()`; non-React modules
  (validation messages, API fallbacks) use `src/i18n/translate.ts`.
- `src/index.tsx` renders once `src/i18n/config.ts` resolves, then wires
  `setLanguageProvider` so every API call sends `Accept-Language`. `<html lang>`
  follows the active language (ls-i18n); the shared language selector lives in
  the header's avatar menu (signed in) or the toolbar below it (guests), and
  detection is cookie-first (`django_language`).
- Tests: `src/setupTests.ts` loads `src/i18n/testConfig.ts` (German default); an
  English test changes the language explicitly.
- The static Vite shells (`index.html`, `public/index.html`) carry the German
  default `lang="de"` and a German `<noscript>`; a no-JS page cannot use the
  runtime catalog.
- Conventions: [ADR 0032](../docs/topics/architecture/adr/0032-i18n-strategy.md) and
  [ADR 0033](../docs/topics/architecture/adr/0033-i18n-catalog-keys.md).
