# gamedays/ — AGENTS.md

> Module guide. For repo-wide commands, testing setup, and deployment policy see the [root AGENTS.md](../AGENTS.md).

## Purpose
The **core domain app** and the heart of LeagueSphere. Owns the central data model for
competitions and the scheduling/results business logic that most other apps read from.

## Role in the system
This is the source of truth for the shared domain objects. Other apps depend on it:
- [teammanager](../teammanager/AGENTS.md) manages the `Team`/roster models defined **here**.
- [league_table](../league_table/AGENTS.md) computes standings from `Gameinfo`/`Gameresult`.
- [gameday_designer](../gameday_designer/AGENTS.md) applies schedule templates to create `Gameday`s.
- [scorecard](../scorecard/AGENTS.md), [liveticker](../liveticker/AGENTS.md), and
  [journey](../journey/AGENTS.md) read/write game data through this app's models and API.

## Key models (`models/__init__.py`, `models/team_leave.py`)
`Season`, `League`, `Association`, `Club` (+ `TeamCategory`, venue coordinates `venue_latitude`/`venue_longitude`, `venue_coordinate_override`, `venue_geocoded_address`; #3245), `ClubHistoryEntry`, `Team` (`Team.club`,
`Team.category`, `Team.is_sg`/`Team.sg_clubs` for Spielgemeinschaften, #3243, `Team.club_changed_on` for the
leave/rename workflow, #3266), `TeamNameHistory` (former names with half-open `[valid_from, valid_until)`
windows, #3266), `TeamLeaveRenameRequest` (pending/approved/rejected leave-club + rename workflow, #3266,
both defined in `models/team_leave.py` and re-exported from `models/__init__.py`),
`SeasonLeagueTeam`, `Gameday` (optional `Gameday.venue` FK to `Club`; a blank address inherits the venue address; #3245), `Gameinfo`,
`Gameresult`, `GameOfficial`, `GameSetup`, `TeamLog`, `UserProfile`, `Person`,
`Permissions`/`UserPermissions`, `Achievement`/`PlayerAchievement`,
`GamedayDesignerState`. **Team lives here, not in teammanager.**

Team applications (#3251) add `TeamApplication` (one row per gameday+team,
FIFO by `created_at`, mirroring `OfficialGamedaySignup`) and
`GamedayApplicationLink` (hashed shareable token, JoinLink pattern), plus the
`Gameday.application_opens_at`/`application_closes_at` window and the
`allow_teams_to_apply_override` tri-state override of
`LeagueSeasonConfig.allow_teams_to_apply`. Rules live in
`service/team_application_service.py`, pages in `application_views.py`.

Flag & Fun tournament registration (#3134) lives in `models/flagfun.py`
(`FlagFunRegistration`, additional team/referee children and the append-only
`FlagFunEvent` analytics row), with rules in `service/flagfun_service.py` and
analytics capture in `service/flagfun_events.py`. Retention:
`manage.py purge_old_flagfun_events` deletes `FlagFunEvent` rows older than
400 days (dry-run unless `--execute`). Forms and pages are in
`flagfun_forms.py` / `flagfun_views.py` (templates
`templates/gamedays/flagfun/`, JS `static/gamedays/js/flagfun.js`); known
referee options come through the `officials_hooks.flagfun_official_options`
hook (`officials` registers it). Help topic: `/help/flagfun-registrations/`.

## Associations (Verbände) (#3548)

`Association` (`models/association.py`) is the umbrella organisation above
leagues and clubs: unique `abbr`/`slug`, name, logo, validated social URLs and a
`parent` self-FK (`PROTECT`, system-admin managed, cycle/self-parent refused by
`clean()`); `AssociationHistoryEntry` is the append-only audit trail written
only via `AssociationHistoryService.record(...)`. `League.association`
(`PROTECT`, nullable) records league **ownership** and is distinct from the D39
participation filter (`association_league_ids`). `Club.is_representative` flags
a national/representative club and its teams: `gamedays/service/club_visibility.py`
keeps them out of public club/team lists (club directory, venue map, omnisearch,
DAL, public aggregates), while the association dashboard shows them explicitly.
Read services live in `service/association_metrics.py` (owned leagues, member
clubs, children, gameday union with drafts hidden, representative teams) and
`roster/service/association_roster_metrics.py`.
`manage.py seed_associations` seeds IFAF/AFVD and the hierarchy/league mapping
explicitly and idempotently (`--dry-run`, unassigned report; ambiguous leagues
stay `NULL`; `OHNE` stays parentless/hidden); the mapping is owner-reviewed
before seeding real data. Feature docs:
[docs/topics/features/associations/overview.md](../docs/topics/features/associations/overview.md).

## Service layer (`service/`)
This is where the real logic lives — read it before changing behavior:
- `gameday_service.py`, `game_service.py`, `gameday_form_service.py` — gameday/game orchestration.
- `gameday_status.py` — `advance_gameday_status`, the one rule that moves a gameday to
  IN_PROGRESS/COMPLETED as its games are played (scorecard start/finalize, the result API and the
  classic schedule form). A draft with a played game moves on too and becomes public.
- `schedule_resolution_service.py`, `bracket_resolution.py`, `placeholder_service.py` —
  tournament progression + playoff placeholder resolution (see root AGENTS.md § placeholder teams).
- Designer canvas: `gamedays` keeps the `GamedayDesignerState` model but reads no canvas schema; publish, progression, validation, auto-assign and result mirroring live in `gameday_designer/service/` and are called through `service/designer_hooks.py`.
- `designer_table_rules.py` — how the gameday tables (`GamedayModelWrapper`) read games published from the Designer: grouped by stage, placements by game name ("Final" → "P1"). The stored `standing` stays the game name, which the bracket resolves by.
- `league_season.py`, `league_statistics.py`, `league_statistics_page.py` — season selection, player/team statistics and the statistics page tables.
- `league_dashboard.py` — everything the league dashboard shows, as plain data so the templates never query (`templates/gamedays/dashboard/`, one partial per tile).
- `gameday_list.py` — the all-leagues gameday list: upcoming (default, runs past the year's end unless the URL names a season) and past (`?view=past`, newest first), both in pages of up to 30 gamedays with whole days (`?page=`; today's come on top of page 1 and do not count), the latest past gamedays when nothing is upcoming, and the league links. `list_url` builds every address of the list (tabs, pager, canonical/`og:url`; `isExtern` embeds keep their flag); pages from 2 on are `noindex,follow`. `?showAllGames=true` (whole season) only serves old links.
- `schedule_rows.py` — the gameday page's schedule as plain dicts (`GamedayService.get_schedule_rows()`)
  and `status_label`; the template does the markup and the escaping.
- `model_wrapper.py`, `model_helper.py`, `wrapper/` — read-model wrappers over the ORM.
- `team_repository_service.py`, `builders.py`, `gamelog.py`, `signals.py`, `gameday_settings.py`.
- `club_history_service.py` — `ClubHistoryService.record`, the single append choke point
  for the append-only `ClubHistoryEntry` audit trail (#3252).
- `fan_display.py` / `fan_display_service.py` — **single source of truth** for fan-facing
  display names (#3267): `Team.display_name -> Club.display_name -> Club.name`, with
  description fallback for SG/clubless teams and deterministic category-badge or
  stable team-id Roman-suffix disambiguation in a view or game. `update_team_display_name` validates, bumps
  `updated_at` and writes `ClubHistoryService.record` for the club (or every member club
  for an SG); management surfaces keep the full unique `Team.description`.
  `fan_display_games.py` annotates game-list rows, `sports_event_ld.py` builds the public
  JSON-LD, and `model_mixins.py` hosts `BumpUpdatedAtOnSaveMixin` (which also normalizes
  `display_name` on save).
- `sg_service.py` — Spielgemeinschaft (SG) validation: `is_sg` teams are co-owned by
  2–5 member clubs via `Team.sg_clubs` (no single `Team.club`); `set_sg_clubs` is
  the only supported membership write path, enforcing the range and auditing each
  added/removed member club (`sg_member_added`/`sg_member_removed`) through
  `ClubHistoryService.record`. `team_belongs_to_club` covers own and co-owned SG
  teams; SG membership never merges clubs for §59.
- `team_name_history.py` — shared historical-name resolver (#3266):
  `team_name_as_of(team, date)` / `team_display_name_as_of` (history row covering
  the date wins, else current fields; prefetch `name_history` in lists),
  `former_names_for`, `find_team_by_description` / `find_team_by_short_name`
  alias lookups for Moodle and legacy account names, and the contiguous
  non-overlapping half-open window validation.
- `venue.py` — pure venue address formatting/geocode query helpers (#3245).
- `deploy_gate.py` — `deploy_gate_counts(now=None)`: active/upcoming game counts for the CI
  production deploy gate (one aggregate query; mirrors the former jq rule; drafts included, fail safe).
- `club_visibility.py` — the shared `dummy` placeholder visibility rule: hides
  the `dummy` club, teams with `location="dummy"` and teams whose club is
  `dummy` from public lists and aggregates (venue map, club directory, club
  page, referee queries). `fan_display.py` applies the same club rule: a
  placeholder team shows its own name ("Gewinner SF1"), never "dummy".
- `venue_geocoding.py` — Nominatim geocoding on `Club.save()`: identifying
  User-Agent, cache-locked ≤1 req/s rate limit, one lookup per changed address,
  manual override, failures leave coordinates blank (coverage list surfaces
  them). `VENUE_GEOCODING_ENABLED` gates it and the root pytest conftest
  disables it so tests never touch the network.
- `venue_map.py` — query-flat venue map state/payload (`load_venue_map_state`
  runs eight fixed queries, no data-dependent prefetch; filters via
  `SeasonLeagueTeam`, club association and `category_bucket`; SG teams appear
  for each member club; drafts hidden). Used by the page and the API.
- `team_leave_rename_service.py` — leave-club + rename workflow (#3266):
  `create_team_leave_rename_request` validates destination/new club, identity
  uniqueness, SG rules (SG has no single club; rename-only, audited on every
  member club) and future/duplicate effective dates; approval updates the
  existing `Team` row in place (stable pk, players stay, no `PlayerlistTransfer`/
  `PlayerBan`), records `TeamNameHistory` and `ClubHistoryEntry` rows
  (`team_removed`, `team_added`, `renamed`) via `ClubHistoryService.record`,
  then triggers the `officials_hooks.sync_team_rename` Moodle hook. Existing
  exact lookups (Moodle description, team account short name) resolve former
  names as aliases.

## API (`api/`)
`api/game_views.py`, `api/gameday_views.py`, `api/result_views.py`, `api/serializers.py`,
routed via `api/urls.py`. `api/views.py` is an import surface that re-exports them (and the
`record_result_correction` / `designer_hooks` patch seams tests use). The result-edit body
lives in `service/result_update_service.py`; publish and designer-state/migration-plan in
`service/gameday_publish_service.py`.
**`api/snapshot.py` (`/api/snapshot/`) is LeagueSphere's only public API** (CORS-readable, versioned,
additive-only within `schema_version` 1; contract in
[docs/topics/features/public-api/snapshot-v1.md](../docs/topics/features/public-api/snapshot-v1.md)).
`api/venue_map.py` (`/api/venues/map/`) is the public read-only venue map endpoint
(anonymous, query-flat, ETag over canonical query + payload; #3245).
`api/deploy_gate.py` (`/api/deploy-gate/`, `api-deploy-gate`) is the public, anonymous, GET-only deploy gate
CircleCI's `auto_approve_hold_production` job reads before auto-approving a prod deploy: counts only
(`active_games`, `upcoming_games`, `window_hours`, `checked_at`), one aggregate query, never cached; the rule
(Europe/Berlin today, 4 h window, drafts included) lives in `service/deploy_gate.py`. Keep it name-free.
All other `/api/` endpoints are internal: anonymous where our pages need them, no CORS, no promise.
**ETag caching is implemented here** — see root AGENTS.md § Query Optimization. Read-heavy
endpoints return HTTP 304 via `@condition(...)`; keep new list/detail endpoints on that pattern.

## Routes (`urls.py`)
`gamedays/` and `gamedays/<year>/` (gameday list), `gamedays/<year>/<league>/` (league dashboard) and `.../statistics`, `gameday/<int:pk>/`, `gameday/new/`. Multi-step gameday creation lives under `wizard/`.
The gameday page (`gameday/<pk>/`, `gameday_detail.html` + `partials/gameday_*.html`, `gameday_detail.css`/`.js`)
is one section per topic (`#spielplan`, `#vorrunden-tabelle`, `#abschlusstabelle`, `#statistik`, `#links`): the script
turns the jump links into tabs, without it every section is visible. `?isExtern` embeds keep the tables and statistics
in closed `<details>` (sites give the iframe a fixed height). Embeds load neither
`brand.css` nor `main.css`, so its CSS needs a Bootstrap fallback for every `--ls-*` token. All staff actions
live in the "Verwalten" panel (`partials/gameday_manage.html`), each behind the decision of the page it opens
(`service/detail_permissions.py`). The panel and the season setup page warn when the league lacks its eligibility
rule or season config (`service/league_readiness.py`, answered by passcheck and league_table hooks). The schedule is one
table (`#schedule`, rows `#game-<id>`) whose rows become entries on phones; it does not use `table-entries`
because each team's points stand beside its name.
The public venue map page is `/venues/map/` (`venue-map-page`, mounted from the root URLconf;
view in `gamedays/venue_map.py`, template `gamedays/templates/venues/map.html`, static
`gamedays/static/venues/venue_map.js`; #3245). Its JSON endpoint is `/api/venues/map/`
(`api-venue-map`).
Team applications (#3251): `gameday/<pk>/apply/` (signed-in team manager),
`gameday/apply/<token>/` (public shareable link) and `gameday/<pk>/applications/`
(organizer's FIFO list + link management).
Flag & Fun registrations (#3134) are mounted at the site root from
`flagfun_urlpatterns`: `/flagfun/` (`flagfun-index`), `/flagfun/new/`
(`flagfun-create`, `?team=<id>` prefill), `/flagfun/<pk>/edit/`
(`flagfun-edit`), POST-only `/flagfun/<pk>/withdraw/` (`flagfun-withdraw`),
`/flagfun/association/<pk>/` (`flagfun-association`) and
`/flagfun/autocomplete/teams/` (`flagfun-autocomplete-teams`). The Team menu
shows **Flag & Fun** to signed-in users.
Staff season rollover: `seasons/`, `seasons/new/`, `seasons/<pk>/update/`,
`seasons/<pk>/leagues/` (+ `copy/` and `<league_pk>/` POST actions) — see
[season rollover](../docs/topics/features/season-rollover/overview.md).

## Conventions & gotchas
- **Every DB-touching test must assert query count** (`assertNumQueries`) and the count must not
  grow with result-set size. Note the known flakiness under `pytest -n` (xdist ordering).
  CI enforces this on changed tests via `scripts/check_query_assertions.py`; a test that genuinely
  cannot assert a stable count needs a reviewed `# query-assertion-exempt: <reason>`.
- Use `select_related()`/`prefetch_related()` on any endpoint returning gameday data.
- Schedule JSON references **placeholder teams** ("P2 Gruppe 1", "Gewinner HF1").
  `ScheduleCreator` creates missing ones (`service/placeholder_team.py`); a missing *chosen*
  team raises `TeamNotExistent` and leaves the old schedule in place.
- A `GamedayDesignerState` row alone does not make a designer gameday: ask `has_canvas`.
  An empty row must not take the bracket away from the legacy strategy, and reading the
  state of a published gameday must not write one (#3391).
- Venue geocoding is disabled in pytest by the root `conftest.py`; geocoding
  tests enable `VENUE_GEOCODING_ENABLED` and mock `requests.get`. The venue map
  endpoint/page query counts are flat (8 API queries, 9 page queries) and must
  stay independent of club/team counts.

## Tests
```bash
cd leaguesphere && pytest gamedays          # requires the LXC MariaDB test DB
pytest gamedays/tests/e2e/ --ds=test_settings  # browser tests (SQLite): dashboard, gameday list, gameday page
```


## CI scope (scoped CI)

Changes here run: **python-gamedays (pytest gamedays/ league_table/) — coupled with league_table.** Scoping details: [Scoped CI](../docs/topics/deployment/scoped-ci.md).

## i18n

- Backend copy uses Django gettext with semantic keys; this app's catalog is
  `locale/<language>/LC_MESSAGES/django.po` (root `locale/` for `league_manager`).
  Update it with `python3 scripts/update_i18n_catalogs.py --app <app>` and never with
  `makemessages` by hand; CI checks it with
  `python3 scripts/update_i18n_catalogs.py --all --existing --check --no-compile`.
- The `de` msgstr is the exact text users see today, the `en` msgstr its translation;
  no empty or fuzzy entries. Conventions:
  [ADR 0033](../docs/topics/architecture/adr/0033-i18n-catalog-keys.md).
