# officials/ — AGENTS.md

> Module guide. For repo-wide commands, testing setup, and deployment policy see the [root AGENTS.md](../AGENTS.md).

## Purpose
Manages **referees/officials**: their licenses, gameday signups, and assignment to games, plus
license reporting (including a Moodle integration).

## Role in the system
Owns official-specific data and links officials to games (`GameOfficial` lives in
[gamedays](../gamedays/AGENTS.md)). Feeds license/duty reporting used for tracking and reimbursement.

## Key models (`models.py`)
`Official`, `OfficialGamedaySignup`, `OfficialLicense`, `OfficialLicenseHistory`,
`OfficialExternalGames` (plus `Empty*` null-object variants),
`OfficialSelfServiceEvent` (append-only self-service outcomes: optional target
official for failed logins, optional actor user, role/action/outcome/reason,
season/league snapshot IDs, bounded metadata and `created_at`), and
`CrewPosition` — the scorecard's crew slots *per league* (`position` is the
exact `GameOfficial.position` wire value, `label` the display name, `order` the
sequence, `required` decides the completeness counter). Rows are **overrides on
top of** the built-in five (`DEFAULT_CREW_POSITIONS`), not a replacement: a row
relabels/reorders an existing position or adds a new one after the defaults, and
one row can never delete a slot — hiding a default is not expressible yet (the
crew-template/count layer). The table therefore only holds overrides; a league
without rows behaves like today.

`OfficialExternalGames.association` is a non-nullable FK to
[gamedays](../gamedays/AGENTS.md)'s `Association` (`on_delete=PROTECT`), migrated
from free text in `0017_officialexternalgames_association_fk.py`; unknown values
are rejected by the shared resolver instead of being stored blank.

## Service layer (`service/`)
- `official_service.py`, `officials_repository_service.py` — core logic + data access.
  `official_service.py` also holds `LICENSE_LEVELS` (`["F1","F2","F3","F4"]`, best-to-worst) and
  `license_rank()` (resolves a possibly year-suffixed license name like `"F1 2027"` to its rank
  index) — the canonical level-parsing shared by every consumer below.
- `signup_service.py` — gameday signup handling; already depends on `league_table.LeagueSeasonConfig`
  for per-gameday officiating quotas (precedent for the dependency below).
- `boff_license_calculation.py`, `game_official_entries.py` — license level calculation from duties.
- `officials_compliance_service.py` — checks whether a game's assigned officials meet the
  minimum-officials-per-license-level thresholds configured on `league_table.LeagueSeasonConfig`
  (a *different* concern from `boff_license_calculation.py`: given already-recorded license
  history, does the assigned staff meet a configured minimum). Also exposes `best_valid_rank()`
  (public - shared with `game_official_licenses.py` below). Reads `league_table.models` directly;
  consumed by [matchreport](../matchreport/AGENTS.md)'s gameday list/detail views, not from within
  this app.
- `crew_positions.py` — the crew slots the scorecard offers for a game
  (`crew_positions_for_game` resolves game → gameday → league;
  `crew_positions_for_league` merges the league's rows onto
  `DEFAULT_CREW_POSITIONS`, sorted by `order` with a stable default-sequence
  tie-break — never an empty list). Edited per league in the Django admin;
  `manage.py seed_crew_positions <liga|--all>` pre-fills a league's labels with
  the defaults once (the defaults are active either way).
- `game_official_licenses.py` — resolves the currently valid license per refereed position
  (Referee/Down Judge/Field Judge/Side Judge) for a batch of games; consumed by matchreport's
  gameday-list CSV export.
- `license_validity.py` — shared license-validity-window logic (a license is valid from
  `created_at` through approximately one year later, `timedelta(days=365)`), used by
  `officials_compliance_service.py` and matchreport's `model_wrapper.py` so the two can't
  independently drift.
- `official_profile.py` — shared official-profile-URL helper, used by both `moodle/moodle_service.py`
  and matchreport's `model_wrapper.py`.
- `association_officials_metrics.py` — association officials aggregates (#3564):
  `association_officials_queryset(association, year, license_filter=...)` is the
  registered ∪ deployed union (official association/team/club association plus
  teams in current-season owned leagues), default valid F1–F4 licence only;
  `association_license_breakdown(association, year)` counts total/F1–F4/no licence.
- `association_officials.py` — association officials list v2 (#3569): legacy
  staff/association-account check, reveal flags (`officials.manage` for contact
  data, `officials.read_unmasked` for names, bound to the association), league-only
  row scoping (`scoped_officials`) and grouping by league/club/flat
  (`build_official_groups`, `license_filter_of`, `group_by_of`).
- `visibility.py` / `name_masking.py` — association-scoped grants add
  `Scopes.association_ids`: gameday signup visibility and list name masking honor
  owned leagues and member-club teams (including SG co-owned teams) for
  association presets.
- `club_referees.py` — club-scoped referee reassignment: validates both the official's
  current team and the destination team against the same club (own teams and co-owned
  SG teams, #3243 via `team_belongs_to_club`), saves locally + one
  `ClubHistoryEntry` (`referee_reassigned`) in one transaction, then triggers the
  Moodle team write-back. The SG-participation seam is
  `team_is_allowed_destination`.
- `moodle/team_writeback.py` — writes `teamname`/`teamid` via `core_user_update_users`
  behind `MOODLE_TEAM_WRITEBACK_ENABLED` (default off); unlinked officials are flagged,
  failures are returned/logged without URL or token, and LeagueSphere is authoritative
  (a later sync — including a Moodle report run while enabled — keeps the local team and
  re-syncs Moodle; when disabled, divergences surface as `team_writeback_issues` in the
  report result). The licence fields `Lizenznummer`/`Lizenzstufe` keep their legacy
  ignore-error-payload behaviour so one rejected profile cannot abort the report.
- `moodle/` — external Moodle license-report integration, and
  `course_signup_sync.py`: the **read-only** copy (uses `MoodleApi(read_only=True)`, which refuses every function but the four reads; one-day courses have no Moodle end date, the day comes from the course name) of one year's license course
  sign-ups into `MoodleCourseSignup` (staff page `moodle-courses/sync/`). Rows
  hold only the Moodle user id and course data and are matched to
  `Official.external_id` when read.
  Team matching resolves current `Team.description` first and former-name
  aliases second (#3266); the `sync_team_rename` hook writes a renamed team's
  new description to linked officials and flags unlinked ones.
- `association_resolution.py` — shared resolver for the free-text association
  values of external games (exact abbreviation → alias map → case-insensitive
  name). Used by the migration, the import and the self-service forms; five
  production values have no association of their own and alias to an existing
  one.
- `gamedays_hooks.py` — implementations of the hooks `gamedays` exposes
  (registered on app start): signup detail contributor, current licenses,
  Moodle team-rename sync, and `flagfun_official_options` — the deterministic
  `{"id", "name"}` list of all officials used by the Flag & Fun registration
  form's additional-referee picker (name from first/last name, falling back to
  the linked user's username or `str(official)`).

## Self-service (`selfservice/`, `forms_selfservice.py`)
Officials manage their own duties after a Moodle (offd.de) login; staff can do
the same for anyone. `can_edit_official()` is the permission gate — a Moodle user
is bound to their own `Official` (a posted `official_id` is ignored unless staff)
and every write view, all behind `SelfServiceWriteMixin`, rechecks the target
row's owner server-side.

`selfservice/` is a package with the old import path kept intact: everything used
to be importable from `officials.selfservice` is re-exported from
`selfservice/__init__.py`, so call sites and tests did not change.
- `identity.py` — the remember-me cookie, `restore_moodle_session` and the two
  name matchers (`name_matches_official` for display, `official_name_in_typed_name`
  for the write gate).
- `policy.py` — `can_edit_official`, `SelfServiceWriteMixin`, `can_take_over_typed_name`
  and `can_reclaim_official`. These four predicates are the ones RBAC (#2594)
  will fold into its policy kernel; they move verbatim, never rewritten.
- `navigation.py` — `safe_next` (the open-redirect guard), `login_url_for`, the
  `*_url` return helpers and the `view-officials-selfservice-*` URL names.
- `views/` — one module per group: `claim.py`, `assignment.py` (add, unassign,
  my assignments), `external.py` (edit, delete, multi-add) and `dffl.py`.

Behaviour of the self-service views (unchanged by the split):
- claim/take over a `GameOfficial` row, add an assignment,
  clear an official (`unassign`), edit/delete external games, clear a DFFL
  assignment (`DfflGameDeleteView` keeps the row with its typed name and
  position and only sets `official=None`), and add several external games at
  once. `einsaetze/meine/` is the filtered "my duties" view (and
  `einsaetze/offen/` the unassigned-rows view); `meine-einsaetze/` is the
  separate `MyAssignmentsView` redirect to the profile gamelist.
- `forms_selfservice.py` — `ExternalGameForm`/`ExternalGameFormSet` (association
  dropdown, multi-row add) and `AddAssignmentForm` (gameday → game → position).
- `events.py` — best-effort capture into `OfficialSelfServiceEvent` for Moodle
  login outcomes and self-service writes/blocked gates. It whitelists numeric
  metadata (`rows`, `row_kind`), rejects unknown reason text, stores no names,
  comments or credentials, and catches insert failures so the user action still
  succeeds. `purge_old_official_selfservice_events` deletes rows older than 400
  days (dry-run unless `--execute`).
- Routes in `urls.py`, all named `view-officials-selfservice-*`:
  `gameofficial/<pk>/claim/`, `gameofficial/add-assignment/`,
  `gameofficial/<pk>/unassign/`, `gameofficial/<pk>/delete/` (clear a DFFL
  assignment), `external/<pk>/edit/`, `external/<pk>/delete/`,
  `external/multi-add/`.

## Alle Einsätze (`duty_views.py`, `service/duty_list.py`)
`GameOfficialListView` (re-exported by `views.py`) serves `einsaetze/`, its `meine/`, `offen/` and
year routes and `team/<pk>/gamelist/`. Page styles: `static/officials/css/duties.css`.
- Rows are grouped by gameday and game: today and later first, then newest first. A page holds 10
  whole gamedays; `gameday_entries` lists them with their counts in one query and only the rows of
  the current page are loaded. The query count does not depend on the rows (`test_duty_list.py`).
- Filters `open=1`, `mine=1` and the search `q` combine and stay in every link of the page.
- **The search must not give a masked name away.** `duties_by_person` finds rows by name (every
  word, any order) or by the person's team; only those whose name the visitor reads
  (`_revealed_rows`, the rule that masks the list) or that are the visitor's own count as hits. The
  person's team shows on the same rows only. Gamedays, crews and playing teams are public.
- The logged-out page is cached per address for 5 minutes at most and never past midnight, on the
  server and in browsers. Saving a crew row or a gameday drops the server's copy at once, but
  kick-off times, fields and pairings (`Gameinfo`, `Gameresult`) do not: those writes are frequent on
  a gameday, so they wait for the short lifetime instead. Midnight, because the page tells today
  from the past. Only the bounded parameters in `_STORED_PARAMETERS` are stored: never a search, so
  names never get into a cache key.
- Claim and unassign links carry `next` with the filters and `#einsatz-<id>`, which unfolds the
  gameday and scrolls to the line. In a narrowed list (filter, search, team) the line may be gone
  afterwards, so they lead to `#spieltag-<id>`.

## API & routes
- `api/` (`views.py`, `serializers.py`, `urls.py`) — official data endpoints,
  incl. `GET /api/officials/crew-positions/game/<id>` for the scorecard's
  preparation screen (`[{position, label, order, required}]`, configured or
  default — same shape).
- `urls.py`: `moodle-report/` — license report export;
  `moodle-courses/sync/` — course sign-up sync;
  `<abbr>/list/` and `<abbr>/list/csv/` now answer `301` to the association slug
  URLs (unknown abbreviation `404`). The v2 list lives at
  `/association/<slug>/officials/` (`association-officials`, public read; group by
  league/club/flat, licence filter valid/all/unlicensed, registered ∪ deployed
  union, league-only row scoping, masked names/contact by association-bound grants,
  summary/search/courses/CSV) and `/association/<slug>/officials/csv/`
  (`association-officials-csv`, `officials.manage` on the association). `course_signup_views.py`
  holds the CSV view; `views.py` holds the v2 list and legacy redirects.

## Working with Moodle locally
- `python -m officials.tests.fake_moodle --port 8099`, then
  `MOODLE_URL=http://127.0.0.1:8099` and any `MOODLE_WSTOKEN` in `.env`.
  The fake records `core_user_update_users` calls in `server.updates` for tests.
- Team write-back is off unless `MOODLE_TEAM_WRITEBACK_ENABLED=true`; never point it at a
  real write-capable token locally or on staging.
- `python manage.py moodle_probe [--course ID]` reads structure (no personal
  values) from the configured Moodle, to check what the fake assumes.
- `list_cache.py` holds the versioned cache of the public assignment list; saving a crew row or a
  gameday drops it, everything else waits for its 5 minutes.
- ⚠️ `moodle-report/` **writes** license data to Moodle profiles. Never open it
  locally or on staging with a real, write-capable token.

## Conventions & gotchas
- `Empty*` classes are **null-object** placeholders — return them instead of `None` where the
  existing code expects a license/history object.
- License levels are **calculated** from game entries; change the calculation in
  `boff_license_calculation.py`, not at call sites.

## Tests
```bash
cd leaguesphere && pytest officials
```


## CI scope (scoped CI)

Changes here run: **python-officials (pytest officials/tests/).** Scoping details: [Scoped CI](../docs/topics/deployment/scoped-ci.md).

## i18n

- Backend copy uses Django gettext with semantic keys; this app's catalog is
  `locale/<language>/LC_MESSAGES/django.po` (root `locale/` for `league_manager`).
  Update it with `python3 scripts/update_i18n_catalogs.py --app <app>` and never with
  `makemessages` by hand; CI checks it with
  `python3 scripts/update_i18n_catalogs.py --all --existing --check --no-compile`.
- The `de` msgstr is the exact text users see today, the `en` msgstr its translation;
  no empty or fuzzy entries. Conventions:
  [ADR 0033](../docs/topics/architecture/adr/0033-i18n-catalog-keys.md).
