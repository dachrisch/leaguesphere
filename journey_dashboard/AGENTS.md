# journey_dashboard/ — AGENTS.md

> Module guide (frontend-only). For repo-wide commands, testing setup, and deployment policy see
> the [root AGENTS.md](../AGENTS.md).

## Purpose
The **React app for the Game Progress dashboard** — a paginated gameday schedule with live score
updates across a 21-day window (7 days past, 14 days future).

## Role in the system
Pure frontend; the **backend counterpart is [journey](../journey/AGENTS.md)**. This app consumes
`GameProgressViewSet` (read-only denormalized gameday + games + scores) and filters by league,
season and club via query params; both the page and APIs require a signed-in user. There is
**no Django app in this folder** (no `apps.py`).

## Frontend (React — TypeScript)
- Entry: `src/main.tsx` → `src/App.tsx`.
- `src/api/` — calls to the journey progress API (`/api/game-progress/`) and the
  club metrics API (`/api/journey/club-metrics/`). Club options and the selected
  club use the additive `display_name` fan brand (falling back to the legal
  `name`, #3267); game progress rows carry additive `home_display`/`away_display`.
- `src/components/game-progress/` — the progress feed plus the league/season/club
  filter bar (`GameProgressFilters.tsx`, text filters debounced 300 ms) and the
  selected club's metrics card (`ClubMetricsCard.tsx`, fed by `hooks/useClubMetrics.ts`
  from `GET /api/journey/club-metrics/`). The card keeps the previous data visible
  during a refetch and shows loading/error/empty/select states; `useGameProgress` and
  `useClubMetrics` ignore stale responses from an older filter/club selection.
  New club-metrics types alias the generated `ls-client` contract rather than
  re-declaring it.
- `src/components/`, including `OfficialsSelfServiceMetrics.tsx` (the
  Officials Self-Service dashboard section with 7/30/90-day tabs, gauges,
  self-vs-on-behalf splits, blocked reasons and an honest empty state),
  `FlagFunMetrics.tsx` (privacy-safe Flag & Fun registration activity from
  `GET /api/journey/flagfun-registration-stats/`: 7/30/90-day tabs, created /
  withdrawn / blocked cards, adoption, name quality, free-text share, lead
  time and a per-association table; no individual names or comments),
  `ClubManagementMetrics.tsx` (club/team data coverage, creation/rename/move
  activity, leave/rename funnels and the stuck pending-request backlog from
  `GET /api/journey/club-management-stats/`),
  and `RosterManagementMetrics.tsx` (roster adoption, transfer/request funnels,
  bans, sideline presence, season readiness and a per-league table from
  `GET /api/journey/roster-management-stats/`),
  `src/types/` (+ `types.ts`), `src/i18n/` (localized),
  `src/styles/` + `src/index.css`, `src/utils/`, `src/trackEvent.ts` (one-line
  switch to the shared `ls-client` analytics helper; `trackEvent.legacy.ts`
  keeps the original token body).
- Colours come from the shared theme (`league_manager/css/brand.css`): use `var(--bs-*)`, or
  `var(--ls-*, <fallback>)` where Bootstrap has no token (the Vite dev page loads no
  `brand.css`). Hex values stay only for data series: the funnel stages (`GamedayFunnel`) and
  the journey categories (`--cat-*` in `UserJourneys.css`).
- Built with Vite (`vite.config.ts`) into `static/` for Django `collectstatic`.

## Conventions & gotchas
- Data shape is driven by the journey serializers — coordinate any field changes with
  [journey](../journey/AGENTS.md)`/api/progress_serializers.py`.
- The API is read-only and query-flat; don't add write calls from here.
- TypeScript + Vite; keep `npm run eslint` at **zero errors** (CI blocks merge).

## Tests
```bash
cd leaguesphere/journey_dashboard && npm run test:run
cd leaguesphere/journey_dashboard && npm run eslint
```


## Verify

`npm run verify` runs `test:coverage`, eslint, typecheck/build where declared, and the
Phase 4 diff-scoped frontend branch gate for this app.

## CI scope (scoped CI)

Changes here run: **journey_dashboard_js frontend job (npm --prefix journey_dashboard/); FE-only, no Python tests.** Scoping details: [Scoped CI](../docs/topics/deployment/scoped-ci.md).

## i18n

- Frontend copy lives in `src/i18n/locales/{de,en}/<namespace>.json` (ls-i18n). German is
  the source language and the fallback; keep English filled and run
  `npm run i18n:check` (also part of `npm run verify`).
- Components read `t("ui:…")` from `useTranslation()`; tests keep the German default and
  an English test switches the language explicitly.
- Conventions: [ADR 0032](../docs/topics/architecture/adr/0032-i18n-strategy.md) and
  [ADR 0033](../docs/topics/architecture/adr/0033-i18n-catalog-keys.md).
