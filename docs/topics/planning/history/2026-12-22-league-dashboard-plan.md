# League Dashboard Implementation Plan

> **Status:** completed — archived 2026-12-30.

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:test-driven-development.
> One task = one GitHub issue = one PR in one `gh stack`.

**Goal:** Replace the league-filtered gameday list with a dashboard and rebuild the statistics page.

**Architecture:** Server-rendered Django + Bootstrap 5. Two small service modules in
`gamedays` feed both pages; other apps are reached through the existing hooks.

**Tech Stack:** Django, pandas (optional), Bootstrap 5.3.2 (already in `base.html`), pytest, Playwright.

**Spec:** [2026-12-22-league-dashboard-design.md](2026-12-22-league-dashboard-design.md)

## Global Constraints

- TDD. Every DB test asserts an exact query count; counts must not grow with rows.
- No schema migration. No new JS or CSS library.
- `gamedays` never imports `league_table`, `liveticker`, `roster`; use `*_hooks.py`.
- Draft gamedays: always go through `hide_drafts(qs, authz_actor(request))`.
- User-facing text: msgids `gamedays.dashboard.*` / `gamedays.statistics.*`, German and
  English; run `python scripts/update_i18n_catalogs.py --app gamedays` (on a `.po`
  conflict take the lower branch's file and regenerate).
- Commits: conventional, signed off (`git commit -s`). Push over HTTPS. Never merge.
- Gates before pushing: `black .`, `pytest gamedays league_table`,
  `scripts/check_app_boundaries.py --root .`, `lint-imports`,
  `check_branch_coverage.py`, `check_query_assertions.py`,
  `check_source_size_budget.py`, `check_complexity_budget.py`,
  `check_i18n_backend.py --root .`, `check_po_catalogs.py --root .`,
  `check_scope_coverage.py`.
- No local MariaDB (no `lxc`). Test with
  `CIRCLECI=1 DJANGO_SETTINGS_MODULE=league_manager.settings.test_sqlite <main checkout>/.venv/bin/python -m pytest -p no:cacheprovider`
  from your worktree; CI covers MariaDB.
- Visual reference: `.worktrees/league-dashboard-mockups/` in the main checkout
  (untracked HTML and PNG files).

## Review Focus

- A league name with spaces, parentheses or underscores (`AFVBy (Bayernpokal)`) must link and render.
- A league with gamedays but no `LeagueSeasonConfig`, no assigned teams or no team logs must render 200 with tiles hidden or noted.
- A logged-out visitor must never see a draft gameday in any count, date, list or statistic.
- Jersey numbers only, unless the league allows names: no name may leak through the dashboard.
- In January, picking a league with no gameday this year must land on last year, not an empty page.

---

### Task 1: Shared season selection and statistics calculation

**Branch:** `feat/league-dashboard-stats`. **No visible change.**

**Files:** Create `gamedays/service/league_season.py`, `gamedays/service/league_statistics.py`,
`gamedays/tests/service/test_league_season.py`, `test_league_statistics.py`.
Modify `league_manager/templates/base.html` (wrap the `<main>` class in
`{% block main_class %}container{% endblock %}`). Add this plan and the spec to
`docs/topics/planning/`.

**Produces:**
- `league_season.season_gamedays(league_name: str, year: int, actor) -> QuerySet[Gameday]` (visible, ordered by date, name)
- `league_season.counted(qs) -> QuerySet[Gameday]` (excludes names containing "Final" or "Relegation", case-insensitive)
- `league_season.season_years(league_name: str, actor) -> list[int]` (newest first)
- `league_season.season_record(league_name: str, year: int, actor) -> Season | None`
- `league_statistics.compute_league_statistics(league_name: str, year: int, actor) -> LeagueStatistics`
- `LeagueStatistics(players: list[PlayerStat], teams: list[TeamStat], top_n: int, show_names: bool)`
- `PlayerStat(label, team_id, team, points, touchdowns, one_xp, two_xp, interceptions, safeties)`
- `TeamStat(team_id, team, games, points, allowed, touchdowns, one_xp, two_xp, interceptions, safeties)` with properties `points_per_game`, `allowed_per_game`, `interceptions_per_game`
- `league_statistics.top_players(players, attr: str, n: int) -> list[tuple[int, PlayerStat]]` (value > 0, competition rank, ties with rank <= n included)
- `league_statistics.top_teams(teams, attr: str, n: int, ascending: bool = False) -> list[TeamStat]` (games > 0, ordered by a per-game attribute, then name)

Behaviour to keep from `model_statistics_wrapper.py`: same events, deleted logs and
zero-value PATs excluded, logs without a player excluded, names from
`roster_hooks.season_player_jersey_names` only when
`league_table_hooks.show_player_names` is true (else `#<jersey>`), settings from
`league_table_hooks.season_config` (defaults: names off, top_n 10), points TD 6,
1-XP 1, 2-XP 2, safety 1/2. New: team games/points/allowed from `Gameresult`
(`fh + sh`, `pa`) of games with status `beendet`; team names via
`team_name_history` at `season_reference_date(season)`. Do not delete the old wrapper yet.

**Tests:** `test_final_and_relegation_gamedays_are_not_counted`,
`test_draft_gameday_is_hidden_from_anonymous`, `test_years_newest_first`,
`test_team_points_and_allowed_come_from_finished_results`,
`test_per_game_ranking_beats_total` (team with fewer games and higher average ranks first),
`test_fewest_allowed_ascending`, `test_jersey_labels_when_names_disabled`,
`test_names_when_enabled_with_fallback_to_jersey`, `test_no_logs_gives_empty_players_but_teams`,
`test_query_count_constant` (1 vs 3 gamedays).

### Task 2: Statistics page

**Branch:** `feat/league-dashboard-stats-page` (stacked on 1).

**Files:** Modify `gamedays/views.py` (`GamedayLeagueStatisticView`), rewrite
`templates/gamedays/statistics/league_statistics.html`; create
`templates/gamedays/partials/season_select.html`. Delete
`service/model_statistics_wrapper.py`, `service/league_statistics_service.py` and
their tests once nothing uses them (port any still-relevant assertion first).

**Consumes:** Task 1. **Produces:** `partials/season_select.html` with context
`years`, `selected_year`, `season_url_name`, `league_name`.

Layout per the design's "Statistics page"; Bootstrap `nav-tabs`; `main_class` =
`container-fluid`; phone columns hidden with `d-none d-md-table-cell`; note below on
names and finals.

**Tests:** 200 with data and with no logs; all five player tabs and the team table
render; team row shows per-game value and allowed; names absent when disabled;
drafts excluded; season drop-down links; updated German/English template test;
exact query count.

### Task 3: Dashboard data

**Branch:** `feat/league-dashboard-data` (stacked on 2; may be written in parallel from 1).

**Files:** Create `gamedays/service/league_dashboard.py` and its test.

**Produces:** `build_dashboard(league_name: str, year: int, actor) -> Dashboard` with
`league_name, year, years, first_date, last_date, team_count, gameday_count,
gamedays_played, gamedays_counted, games_finished, games_total,
today: list[GamedayRow], upcoming: list[GamedayRow], past: list[GamedayRow] (newest first),
teams: list[TeamChip], standings: list[Group], league_slug, season_slug`;
`GamedayRow(id, name, date, address, game_count, status: dict|None, running: list)`;
`TeamChip(team_id, name, initials, logo_url)`;
`Group(name, rows: list[dict])` with the keys of `league_table` standing rows.

Rules: `today` = date is today, `upcoming` = later, `past` = earlier. Played/counted
use `counted()`; played = date before today; games finished = status `beendet`.
Teams from `SeasonLeagueTeam(season, league)`, else from the gamedays' results.
Standings via `league_table_hooks.season_config` + `build_standings([config])`,
grouped by `row["group"]`; `[]` without config or rows. `status` from
`liveticker_hooks.today_statuses()`; `running` from `liveticker_hooks.live_feed(ids)`
only when something is live. Initials: first letters of the first two words.

**Tests:** one per rule above, plus empty league (dates `None`, zero counts),
drafts, several groups, fallback teams, logo vs initials, exact and constant query count.

### Task 4: Dashboard page skeleton

**Branch:** `feat/league-dashboard-page` (stacked on 3).

**Files:** Modify `GamedayListView.get` (league given → dashboard); create
`templates/gamedays/league_dashboard.html` and partials
`templates/gamedays/dashboard/{header,upcoming,season_numbers,standings,teams,team_stats,player_stats,past}.html`
(the last five are empty placeholders for Tasks 5–7).

**Consumes:** Task 3, `season_select.html`. **Produces:** context `dashboard`,
`statistics` (`LeagueStatistics`), `show_all`.

One `.row` with `col-lg-*` and `order-*` / `order-lg-*` classes so desktop and phone
orders match the design. `container-fluid`. Keep the ticker badge and the "manage
seasons" button for admins. If the requested year is the current one without
gamedays and `years` is not empty, redirect (302) to `years[0]`.

**Tests:** header dates and placeholders; upcoming rows; live tile replaces upcoming;
"season finished" note; redirect; unknown league is 200; `og_title` kept; existing
list tests updated; exact query count.

### Task 5: Standings and teams tiles

**Branch:** `feat/league-dashboard-standings` (on 4). **Files:** `dashboard/standings.html`, `dashboard/teams.html`, tests.

Tabs only when more than one group; columns per the design; link with
`{% url %}` to the full table when both slugs exist; tile omitted without rows;
logo with alt text or initials circle.

**Tests:** one group (no tabs), three groups, no config (tile absent), team names escaped, link target.

### Task 6: Statistics tiles

**Branch:** `feat/league-dashboard-statistics` (on 4). **Files:** `dashboard/team_stats.html`,
`dashboard/player_stats.html`, a template tag or view context using `top_teams` /
`top_players`, tests.

At most 3 rows per list. Side by side from `lg`, `nav-tabs` below. "All statistics"
links to the statistics page. One note instead of both blocks when there is no data.

**Tests:** values and order, per-game big with total small, players show totals only,
no names when disabled, empty state, link, tabs markup, constant query count.

### Task 7: Past gamedays and compact list

**Branch:** `feat/league-dashboard-past` (on 4). **Files:** `dashboard/past.html`,
`templates/gamedays/gameday_list.html`, `GamedayListView`, tests.

Past: latest three, `?showAllGames=true` shows all. All-leagues list: compact rows
grouped by date, keeping badges and filters. `/gamedays/` without a year shows the
current year, or the latest year with gamedays if the current one has none.

**Tests:** three of N, show all, grouping, year fallback, badges still shown, query count unchanged per row.

### Task 8: Browser tests and docs

**Branch:** `feat/league-dashboard-e2e` (on 7). **Files:** `gamedays/tests/e2e/`
(Playwright, excluded from the default run like the other e2e folders; update
`pytest.ini` and scope mapping), `gamedays/AGENTS.md`, `gamedays/README.md`,
`league_manager/templates/llms.txt` if it describes these pages, help topics that show the old list.

**Tests:** dashboard and statistics page at 1280 and 390 px: no horizontal overflow,
tabs switch, season drop-down navigates.
