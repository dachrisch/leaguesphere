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
- `progress_view.py` — `GameProgressPageView`, the signed-in template view that hosts the SPA
  (`LoginRequiredMixin`; anonymous requests redirect to login).
- `api/progress_views.py` — `GameProgressViewSet`, **read-only** denormalized feed.
  Requires a signed-in user (`CanPermission("analytics.read", legacy=IsAuthenticated)`).
  Filters by `league`, `season` and `club` (id or slug: gamedays with a club team —
  own or co-owned SG — or hosted at the club's venue); an unknown/invalid `club`
  returns an empty 200 feed. The venue match uses the structured `Gameday.venue` FK
  with the legacy free-text fallback (#3245). ETag folds the query, the moving window bounds, club/
  team/gameday/game/result `Max(updated_at)` and League/Season name state; answers
  `304` on `If-None-Match`.
- `api/progress_serializers.py`, `api/progress_urls.py` — API serialization and routing.
- `api/club_metrics.py` — `ClubMetricsView` (`GET /api/journey/club-metrics/?club=<id|slug>`),
  read-only and signed-in like the progress feed. Returns the club selector list plus
  the selected club's 21-day window metrics (venue gamedays, live/recent games,
  referee coverage via `CrewPosition`/`officials_compliance_service`) and season
  aggregates (categories/rosters via `roster.service.club_roster_metrics`, referees
  via `officials.service.club_referees`, W/L/T and points via
  `gamedays.service.club_metrics`). Query-count flat, drafts hidden via `hide_drafts`,
  ETag hashes query params + the full payload (window, metrics, SG inputs) and uses
  Django's conditional-response matching for weak/list `If-None-Match`. An unknown/
  invalid `club` returns 404. Response contract in `api/club_metrics_serializers.py`
  feeds `schema/openapi.yaml` and the generated `ls-client` types. No player names,
  pass numbers or private data; no new event data or schema.
- `api/creation_stats.py` — journey creation statistics.
- `api/officials_selfservice_stats.py` — read-only, aggregate-only officials
  self-service stats (`GET /api/journey/officials-selfservice-stats/`), gated by
  `analytics.read` with the staff legacy fallback. Accepts `days=7,30,90`
  (subset allowed) and `season=<calendar year>`; returns zero-filled windows
  plus the selected season's eligible-official denominator and open `?` backlog.
  Uses fixed aggregate queries (no per-official rows), and excludes
  `Scorecard Judge` from both season gauges.
- `api/flagfun_registration_stats.py` — read-only, privacy-safe Flag & Fun
  registration analytics (`GET /api/journey/flagfun-registration-stats/`),
  gated by `analytics.read` with the staff legacy fallback. Accepts
  `days=7,30,90` (subset allowed) and returns zero-filled windows over
  `FlagFunEvent` metadata only: created/edited/withdrawn/blocked counts,
  distinct teams and submitters, withdrawal rate, public-team adoption,
  name-kind quality, free-text share, lead time and a per-association
  breakdown (association id/abbr/name only). Fixed query count (events,
  eligible public teams via `club_visibility.public_teams`, associations) and
  never returns tournament/team/contact/comments/free-text names.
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
- `api/club_management_stats.py` — read-only club/team management analytics
  (`GET /api/journey/club-management-stats/`) for the club epic: club data
  coverage (logo, contact, address, venue, coordinates, gaps), team structure,
  windowed club-history actions, leave/rename funnels and the all-time pending
  backlog (how many requests are stuck and how old the oldest is). Gated by
  `analytics.read`, query-count flat, ETag guarded, aggregate-only.
- `api/session_report.py` — builds per-session timelines. Merges roster
  `PlayerHistoryEntry` actions (`roster_<action>`, category `roster`) into the
  actor's overlapping journies or groups unattached actions into synthetic
  sessions per user/local day; exposes only internal team/season/player ids in
  event metadata.

## Routes (`urls.py`)
- `''` — dashboard page; `dashboard/` — nested view. API mounted via `api/progress_urls.py`.
- `officials-selfservice-stats/` — the officials self-service aggregate endpoint.
- `flagfun-registration-stats/` — the Flag & Fun registration aggregate endpoint.
- `roster-management-stats/` — the roster-management aggregate endpoint.
- `club-management-stats/` — the club/team-management aggregate endpoint.
- `club-metrics/` — the club selector list and selected-club metrics endpoint.
- Filters by **league**, **season** and **club** via query parameters.

## Conventions & gotchas
- The feed **must** stay query-count-flat: it uses `select_related('league','season')` and
  `prefetch_related('gameinfo_set', 'gameinfo_set__gameresult_set')`. Preserve this when editing
  the viewset — this endpoint is the canonical example of the pattern in root AGENTS.md.
- Everything in this app requires a signed-in user: the progress page redirects anonymous
  visitors to login, and both progress/club-metrics APIs refuse anonymous requests. Drafts
  stay hidden through `hide_drafts(..., legacy_public=True)` (the body does not depend on the
  actor, so the ETag needs no actor scope).
- Unknown/invalid club filter decision: `club-metrics/` answers 404, the progress feed answers
  an empty 200 list; both resolve a value with the same numeric-id-before-slug rule.
- Club metrics reuse the shared helpers (`gamedays.service.club_metrics`,
  `roster.service.club_roster_metrics`, `officials.service.club_referees`) so the club page
  and the dashboard cannot drift; keep them query-flat and aggregate-only.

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
