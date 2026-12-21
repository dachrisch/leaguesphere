# journey/ — AGENTS.md

> Module guide. For repo-wide commands, testing setup, and deployment policy see the [root AGENTS.md](../AGENTS.md).

## Purpose
Backend for the **Game Progress "journey" dashboard** — a live view of game progress across a
21-day window (7 days past, 14 days future). Serves the denormalized gameday + games + scores
feed and tracks journey/event records.

## Role in the system
Pairs one-to-one with the [journey_dashboard](../journey_dashboard/AGENTS.md) React app: this app
exposes the template view and read-only API, the frontend renders it. It reads game data owned by
[gamedays](../gamedays/AGENTS.md).

## Key models (`models.py`)
`Journey`, `JourneyEvent`.

## Key files
- `progress_view.py` — `GameProgressPageView`, the auth-required template view that hosts the SPA.
- `api/progress_views.py` — `GameProgressViewSet`, **read-only** denormalized feed.
- `api/progress_serializers.py`, `api/progress_urls.py` — API serialization and routing.
- `api/creation_stats.py` — journey creation statistics.
- `api/officials_selfservice_stats.py` — read-only, aggregate-only officials
  self-service stats (`GET /api/journey/officials-selfservice-stats/`), gated by
  `analytics.read` with the staff legacy fallback. Accepts `days=7,30,90`
  (subset allowed) and `season=<calendar year>`; returns zero-filled windows
  plus the selected season's eligible-official denominator and open `?` backlog.
  Uses fixed aggregate queries (no per-official rows), and excludes
  `Scorecard Judge` from both season gauges.
- `api/roster_management_stats.py` — read-only, aggregate-only roster management
  analytics (`GET /api/journey/roster-management-stats/`), gated by
  `analytics.read` (staff while the platform switch is off). Derives adoption,
  transfer/request funnels, bans, sideline usage and season readiness at read
  time from the existing roster tables plus `PlayerHistoryEntry` (no new
  JourneyEvents or schema). Accepts `days=7,30,90` (subset allowed, 30 by
  default), `league` (id or exact name) and `season` (name/pk/contains;
  defaults to the current year); returns zero-filled windows plus a season
  breakdown. Uses a fixed query set, hashes the payload for its ETag, and
  never returns notes, pass numbers or player names.
- `api/session_report.py` — builds per-session timelines. Merges roster
  `PlayerHistoryEntry` actions (`roster_<action>`, category `roster`) into the
  actor's overlapping journies or groups unattached actions into synthetic
  sessions per user/local day; exposes only internal team/season/player ids in
  event metadata.

## Routes (`urls.py`)
- `''` — dashboard page; `dashboard/` — nested view. API mounted via `api/progress_urls.py`.
- `officials-selfservice-stats/` — the officials self-service aggregate endpoint.
- `roster-management-stats/` — the roster-management aggregate endpoint.
- Filters by **league** and **season** via query parameters.

## Conventions & gotchas
- The feed **must** stay query-count-flat: it uses `select_related('league','season')` and
  `prefetch_related('gameinfo_set', 'gameinfo_set__gameresult_set')`. Preserve this when editing
  the viewset — this endpoint is the canonical example of the pattern in root AGENTS.md.
- View requires authentication; the API is read-only by design (no write paths here).

## Tests
```bash
cd leaguesphere && pytest journey
```


## CI scope (scoped CI)

Changes here run: **python-designer shard (pytest journey/tests.py journey/api/tests/).** Scoping details: [Scoped CI](../docs/topics/deployment/scoped-ci.md).

## i18n

- Backend copy uses Django gettext with semantic keys; this app's catalog is
  `locale/<language>/LC_MESSAGES/django.po` (root `locale/` for `league_manager`).
  Update it with `python3 scripts/update_i18n_catalogs.py --app <app>` and never with
  `makemessages` by hand; CI checks it with
  `python3 scripts/update_i18n_catalogs.py --all --existing --check --no-compile`.
- The `de` msgstr is the exact text users see today, the `en` msgstr its translation;
  no empty or fuzzy entries. Conventions:
  [ADR 0033](../docs/topics/architecture/adr/0033-i18n-catalog-keys.md).
