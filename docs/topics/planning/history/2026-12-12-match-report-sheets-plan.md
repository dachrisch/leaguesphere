# Match Report Sheets Implementation Plan

> **Status:** completed — archived 2026-12-30.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Turn "Spielberichtsbogen Lite" into a Spieltagsbericht page, a Spielberichtsbogen sub page per game, and A4 print views saved as PDF from the browser.

**Architecture:** A new read service loads one gameday into plain dataclasses in a fixed number of queries. Five server-rendered Django routes use it. The pandas wrapper `MachtreportModelWrapper` stays only for the officials team list and the passcheck CSV.

**Tech Stack:** Django templates, Bootstrap 5.3 (already in `base.html`), print CSS, pytest. No new dependencies, models or migrations.

**Spec:** [2026-12-12-match-report-sheets-design.md](./2026-12-12-match-report-sheets-design.md). Mockup: <https://claude.ai/artifact/PtUnSMQm6jyQmSStHH4V73> (private).

## Global Constraints

- No new data collection, models, migrations or server-side PDF library.
- UI copy is plain German (no translation catalog on `master` yet).
- Access: every route `matchreport.read` on the gameday; player names, pass numbers, roster size and passcheck entries `passcheck.read`; assign/unassign `officials.read_unmasked`; officials and captain names visible to report readers.
- A game that is not part of the gameday answers 404.
- Query count must not grow with the number of games; every DB test asserts it.
- Unfinished game: score and times blank, not zero.
- Penalties are selected with `gameevents.service.vocabulary.PENALTY`, never a string literal.
- 100% branch coverage of changed functions; source files ≤ 900 lines.
- `?isExtern` keeps working on the screen pages.
- Commits: conventional, signed (`git commit -s`), on a feature branch, never on `master`. Add the session's attribution trailer.
- Tests run on MariaDB (`./container/spinup_test_db.sh --fresh`). Without LXC use `DJANGO_SETTINGS_MODULE=league_manager.settings.test_sqlite uv run pytest ...` and say so in the PR.

## Before starting

- Branch `feat/matchreport-sheets` from `master`.
- Check [#2925](https://github.com/dachrisch/leaguesphere/pull/2925). If it has merged, `PlayerlistGameday` comes from `roster.models` instead of `passcheck.models` in Task 1 (lookups are unchanged). If not, whoever merges second changes that one import.
- RBAC lane L11 still lists R6-4 for `matchreport/`. Ask its owner before starting Task 3.

## Review Focus

1. A game id from another gameday in the URL: 404, nothing rendered (Task 3).
2. A reader without `passcheck.read` opening a print view: no player name or pass number anywhere in the HTML (Task 4).
3. A placeholder or missing team on a `Gameresult`, or a penalty without a player number: blank cell, no error (Task 1).
4. A player, team or note containing `<script>`: shown escaped on screen and in print (Tasks 3, 4).
5. A gameday without games, or a youth gameday without any roster: pages render with empty states and no "kein Passcheck" warning (Tasks 2, 4).

## File Structure

| File | Responsibility |
|---|---|
| `matchreport/service/licenses.py` (new) | licence lookup shared by wrapper and report |
| `matchreport/service/report_data.py` (new) | dataclasses and `load_gameday_report` |
| `matchreport/authz.py` | `report_permissions` |
| `matchreport/views.py` | gameday page, game page, two print views |
| `matchreport/templates/matchreport/gameday_detail.html` | rewritten: Spieltagsbericht |
| `matchreport/templates/matchreport/game_detail.html` (new) | Spielberichtsbogen |
| `matchreport/templates/matchreport/print/{base,_gameday_sheet,_game_sheet}.html` (new) | print views |
| `matchreport/tests/report_fixtures.py` (new) | one shared gameday fixture |

---

### Task 1: Game data for the report

**Files:**
- Create: `matchreport/service/licenses.py`, `matchreport/service/report_data.py`, `matchreport/tests/report_fixtures.py`, `matchreport/tests/test_report_data.py`
- Modify: `matchreport/service/model_wrapper.py` (`_get_game_officials_table`, `_license_cell`)

**Interfaces:**
- Produces, in `licenses.py`:
  - `annotate_licenses(officials: QuerySet, on_date: date) -> QuerySet` adds `latest_license` and `last_started_license_date` (move the two subqueries from the wrapper unchanged).
  - `expired_on(last_started: date | None) -> date | None` returns `last_started + 365 days`.
- Produces, in `report_data.py` (all dataclasses):
  - `PlayerRow(jersey: int, name: str, pass_number: str, year_of_birth: int | None, sex: str, lent_from: str = "")`
  - `OfficialRow(game_official_id: int, official_id: int | None, position: str, team: str, name: str, license: str, license_expired_on: date | None)`
  - `PenaltyRow(half: int, time: time, team: str, player: int | None, penalty: str)`
  - `TeamSide(team_id: int | None, name: str, fh: int | None, sh: int | None, total: int | None, captain: str, penalties_fh: int, penalties_sh: int)`
  - `GameReport(gameinfo_id: int, number: int, scheduled: time, field: int, status: str, started: time | None, finished: time | None, officiating_team: str, home: TeamSide, away: TeamSide, note: str, officials: list[OfficialRow], penalties: list[PenaltyRow], violations: list[str])`
  - `GamedayReport(gameday: Gameday, games: list[GameReport], compliance: GamedayComplianceStatus)` with `game(gameinfo_id: int) -> GameReport | None`
  - `load_gameday_report(gameday: Gameday, *, rosters: bool) -> GamedayReport` (`rosters` is used from Task 2).
- Produces, in `report_fixtures.py`: `report_gameday(games: int = 1) -> Gameday` with date `2027-05-01`; each game is "beendet", field 1, home "Adler Demo" (13/7), away "Bären Demo" (6/6), officiating "Falken Demo" (each team is created with `name` and `description` both set to that value, because `TeamFactory` otherwise fills `description` from a sequence), captains "Muster"/"Fiktiv", note "Unterbrechung", kick-off 11:02, end 11:41, one Referee "Schmidt", one penalty (half 1, away, number 9, "Holding").

Rules: every team name shown (sides, penalties, rosters) is `Team.description`, as today; the officiating team and the passcheck entry keep `Team.name`, also as today. Games ordered by `(scheduled, field, pk)` and numbered from 1; officials ordered Referee, Down Judge, Field Judge, Side Judge, Scorecard Judge, then others; penalties ordered by `(half, created_time)`, `isDeleted=False`; `total` is `None` only when `fh` and `sh` are both `None`, else missing halves count 0; missing team or captain is `""`.

- [ ] **Step 1: Write the failing tests**

```python
class TestLoadGamedayReport(TestCase):
    def test_maps_a_finished_game(self):
        gameday = report_gameday()
        with self.assertNumQueries(EXPECTED):
            report = load_gameday_report(gameday, rosters=False)
        game = report.games[0]
        assert (game.number, game.home.name, game.home.total) == (1, "Adler Demo", 20)
        assert (game.away.total, game.away.penalties_fh, game.away.penalties_sh) == (12, 1, 0)
        assert (game.started, game.finished) == (time(11, 2), time(11, 41))
        assert (game.home.captain, game.note) == ("Muster", "Unterbrechung")
        assert [o.position for o in game.officials] == ["Referee"]
        assert game.penalties[0].player == 9

    def test_query_count_does_not_grow_with_games(self):
        gameday = report_gameday(games=6)
        with self.assertNumQueries(EXPECTED):  # same constant as above
            assert len(load_gameday_report(gameday, rosters=False).games) == 6
```

Also: `test_unfinished_game_has_blank_score` (`total is None`, `started is None`); `test_missing_team_and_player_number_are_blank` (result with `team=None`, penalty with `player=None`: `name == ""`, `player is None`); `test_deleted_penalty_is_ignored`; `test_officials_sorted_by_position`; `test_expired_licence` (licence created `2026-01-10`: `license == ""`, `license_expired_on == date(2027, 1, 10)`); `test_game_returns_none_for_foreign_id`; `test_gameday_without_games` (`games == []`). Set `EXPECTED` to the measured number after Step 3 and keep it identical in both tests.

- [ ] **Step 2: Run and see them fail**

Run: `uv run pytest matchreport/tests/test_report_data.py -v` — Expected: FAIL, module `report_data` not found.

- [ ] **Step 3: Implement `licenses.py` and `report_data.py`**

One query each for game infos (`select_related("officials")`), results, game setups, officials (annotated), and penalty logs, all filtered by `gameinfo__gameday`, then grouped in Python. Violations come from `compute_gameday_officials_compliance([gameday.pk])`. Point the wrapper at `annotate_licenses` and `expired_on`.

- [ ] **Step 4: Run the app's tests**

Run: `uv run pytest matchreport -v` — Expected: PASS, including the unchanged wrapper and CSV tests.

- [ ] **Step 5: Commit** — `feat(matchreport): load a gameday report in a fixed number of queries`

---

### Task 2: Rosters, passchecks, officials summary

**Files:**
- Modify: `matchreport/service/report_data.py`, `matchreport/tests/report_fixtures.py`
- Test: `matchreport/tests/test_report_data.py`

**Interfaces:**
- Consumes: Task 1.
- Produces:
  - `TeamSummary(team_id: int, name: str, players: list[PlayerRow])`
  - `PasscheckRow(created_at: datetime, official_name: str, account: str, team: str, note: str)`
  - `OfficialSummary(official_id: int | None, name: str, license: str, license_expired_on: date | None, games: list[int])`
  - New `GamedayReport` fields: `rosters_visible: bool`, `teams: list[TeamSummary]`, `passchecks: list[PasscheckRow]`, `officials: list[OfficialSummary]`
  - Properties: `has_any_roster -> bool`, `penalty_totals -> list[tuple[str, int]]`, and `players_of(team_id: int | None) -> list[PlayerRow]`
  - Fixture gains `with_rosters: bool = False`: two home players (`gameday_jersey=3` "Muster, Alex", pass "10401", born 1999; `gameday_jersey=7`, born 1999), one away, one passcheck for home with note "nachgereicht".

Rules: `teams` = teams that play plus teams with a roster, ordered by name; players ordered by jersey, where `jersey` is `PlayerlistGameday.gameday_jersey` (never `Playerlist.jersey_number`, and the fixture sets it explicitly since the factory default is random); `name` is "Nachname, Vorname"; `sex` is the `Person.SEX_CHOICES` label or `""`; `officials` grouped by `official_id`, or by name when there is none; with `rosters=False` run no roster or passcheck query and return empty lists.

Borrowed players: the passcheck saves a player lent by a partner team under the *lending* team's playerlist, with no record of whom they played for. So a roster row whose team does not play on this gameday is listed under every playing team whose `TeamRelationship.additional_teams` contains that team, with `lent_from` set to the lender's description, and the lender gets no entry of its own. A lender that plays itself keeps its players. Without a matching relationship the team keeps its own entry. Known limit: relationships are read as they are today, not as on the gameday. The sheets show `lent_from` as "(aus <Team>)" after the name. One query for the relationships.

- [ ] **Step 1: Write the failing tests**

```python
    def test_rosters_and_passchecks(self):
        report = load_gameday_report(report_gameday(with_rosters=True), rosters=True)
        adler = next(t for t in report.teams if t.name == "Adler Demo")
        assert [p.jersey for p in adler.players] == [3, 7]
        assert adler.players[0].pass_number == "10401"
        assert report.passchecks[0].note == "nachgereicht"
        assert report.has_any_roster

    def test_without_permission_nothing_about_players_is_loaded(self):
        gameday = report_gameday(with_rosters=True)
        with self.assertNumQueries(EXPECTED):
            report = load_gameday_report(gameday, rosters=False)
        assert report.passchecks == []
        assert all(t.players == [] for t in report.teams)
```

Also: `test_officials_summary_lists_games` (2 games, same referee: `games == [1, 2]`); `test_penalty_totals` (`[("Adler Demo", 0), ("Bären Demo", 1)]`); `test_no_roster_at_all` (`has_any_roster is False`); `test_borrowed_player_is_listed_under_the_borrowing_team` (a `TeamRelationship` of "Adler Demo" with a non-playing "Luchse Demo", one selected "Luchse Demo" player: in `players_of(adler)` with `lent_from == "Luchse Demo"`, and no "Luchse Demo" entry in `teams`); query count with `rosters=True` identical for 1 and 6 games.

- [ ] **Step 2: Run and see them fail** — `uv run pytest matchreport/tests/test_report_data.py -v`
- [ ] **Step 3: Implement** the fields and properties above.
- [ ] **Step 4: Run** `uv run pytest matchreport -v` — Expected: PASS.
- [ ] **Step 5: Commit** — `feat(matchreport): add rosters, passchecks and officials to the report data`

---

### Task 3: Screen pages

**Files:**
- Modify: `matchreport/views.py`, `matchreport/authz.py`, `matchreport/urls.py`, `matchreport/constants.py`, `matchreport/templates/matchreport/gameday_detail.html`, `matchreport/service/matchreport_service.py`, `matchreport/service/model_wrapper.py`
- Create: `matchreport/templates/matchreport/game_detail.html`, `matchreport/tests/test_report_pages.py`
- Test (update): `matchreport/tests/test_views.py`, `test_matchreport_rbac.py`, `test_action_column_gating.py`, `test_gameday_official_actions.py`, `test_gameday_action_return_urls.py`, `test_services.py`, `test_model_wrapper.py`

**Interfaces:**
- Consumes: `load_gameday_report`.
- Produces:
  - `authz.ReportPermissions(passchecks: bool, names: bool)` and `authz.report_permissions(request, gameday) -> ReportPermissions` (move the two `decide(...)` calls out of the detail view).
  - `MATCHREPORT_GAME_DETAIL = "matchreport-game-detail"`, path `gameday/<int:pk>/game/<int:game_pk>/`
  - `MatchreportGameDetailView(GamedayReportMixin, View)`
  - Both screen views put `report: GamedayReport` and `permissions` in the context; the game view adds `game`, `previous_game`, `next_game`.

Content and order: as in the spec sections "Spieltagsbericht" and "Spielberichtsbogen", laid out as in the mockup. Exact copy: titles "Spieltagsbericht" and "Spielberichtsbogen"; denied roster or passcheck area "Du hast keine Berechtigung, diese Daten zu sehen."; no roster "Kein Passcheck"; game page line "Zuordnungen können hier direkt angepasst werden."; action buttons "Zuordnen" (`btn btn-sm btn-outline-primary`) and "Zuordnung aufheben" (`btn btn-sm btn-outline-danger`, only when `official_id`). Action links carry `?next={{ request.path|urlencode:"" }}`. Expired licence: "abgelaufen seit dd.mm.yyyy", muted italic. Licence number is `#<official_id>` linking to `official_profile_gamelist_url(official_id, gameday.date.year)`; add it as `OfficialRow.profile_url` and `OfficialSummary.profile_url` (`""` without an official). No `|safe` in either template.

- [ ] **Step 1: Write the failing tests** in `test_report_pages.py`

```python
    def test_game_page_shows_the_sheet(self):
        gameday = report_gameday(with_rosters=True)
        game = gameday.gameinfo_set.get()
        self.client.force_login(UserFactory(is_staff=True))
        pin_request_path_caches()
        with self.assertNumQueries(EXPECTED):
            resp = self.client.get(reverse(MATCHREPORT_GAME_DETAIL, args=[gameday.pk, game.pk]))
        self.assertContains(resp, "Spielberichtsbogen")
        self.assertContains(resp, "10401")
        self.assertContains(resp, "Holding")

    def test_game_of_another_gameday_is_404(self):
        first, other = report_gameday(), report_gameday()
        url = reverse(MATCHREPORT_GAME_DETAIL, args=[first.pk, other.gameinfo_set.get().pk])
        # staff login, assertNumQueries
        assert self.client.get(url).status_code == HTTPStatus.NOT_FOUND
```

Also, each with a query count: anonymous is redirected to login and signed-in non-staff gets 403 on the game page; reader without `passcheck.read` sees the denial copy and not "10401" or "Muster, Alex" (build the grant as `test_matchreport_rbac.py` does); note `<script>x</script>` appears escaped; gameday page links every game page and keeps the passcheck CSV link and `reason_not_checked`; gameday without games returns 200; `?isExtern=1` renders without the site header on both pages; previous/next links on a three-game day.

- [ ] **Step 2: Run and see them fail** — `uv run pytest matchreport/tests/test_report_pages.py -v`
- [ ] **Step 3: Implement** views, permissions, route and templates.
- [ ] **Step 4: Port the existing tests** from `context["info"]` to `context["report"]`. Every behaviour they assert stays asserted: permissions, violation flags and texts, action links and `next` values. Re-measure pinned query counts; each must be lower than before (56–65) and independent of the game count.
- [ ] **Step 5: Remove what lost its last caller.** `git grep -n "get_staff_passcheck_details\|get_passcheck_player_details\|get_gameday_passcheck_team_players_dict"` — delete each with its tests if only `matchreport` used it. Keep `get_gameday_match_report` (officials team list) and `get_passcheck_player_list` (CSV).
- [ ] **Step 6: Run** `uv run pytest matchreport officials -q && python3 scripts/check_view_actions.py --root . --base origin/master` — Expected: PASS.
- [ ] **Step 7: Commit** — `feat(matchreport): Spieltagsbericht page and a Spielberichtsbogen per game`

---

### Task 4: Print views

**Files:**
- Create: `matchreport/templates/matchreport/print/base.html`, `print/_gameday_sheet.html`, `print/_game_sheet.html`, `matchreport/tests/test_report_print.py`
- Modify: `matchreport/views.py`, `urls.py`, `constants.py`, `templates/matchreport/gameday_detail.html`, `game_detail.html`

**Interfaces:**
- Consumes: Task 3 views and permissions.
- Produces:
  - `MATCHREPORT_GAMEDAY_PRINT = "matchreport-gameday-print"`, `gameday/<int:pk>/print/` (`?games=all` adds every game sheet)
  - `MATCHREPORT_GAME_PRINT = "matchreport-game-print"`, `gameday/<int:pk>/game/<int:game_pk>/print/`
  - `MatchreportGamedayPrintView`, `MatchreportGamePrintView` (both `GamedayReportMixin`)

`print/base.html` is standalone (no site header, footer or external assets), with inline CSS:

```css
@page { size: A4 portrait; margin: 10mm; }
.sheet { break-after: page; }
.sheet:last-child { break-after: auto; }
thead { display: table-header-group; }
tr { break-inside: avoid; }
@media print { .no-print { display: none; } }
```

It calls `window.print()` on load and has a `.no-print` button "Drucken / Als PDF speichern" and a link "Zurück".

Sheet content follows the spec and mockup. Roster columns "Nr", "Name", "Passnr." only, padded to at least 12 rows. Signature labels: game sheet "Kapitän Heim: …", "Kapitän Gast: …", "Hauptschiedsrichter: …" (first official with position "Referee", else blank); gameday sheet "Spieltagsleitung (Name, Unterschrift)", "Ort, Datum". Screen buttons: gameday page "Spieltagsbericht PDF" and "Alles als PDF"; game page "Als PDF".

- [ ] **Step 1: Write the failing tests**

```python
    def test_print_all_contains_one_sheet_per_game(self):
        gameday = report_gameday(games=3)
        url = reverse(MATCHREPORT_GAMEDAY_PRINT, args=[gameday.pk])
        # staff login, assertNumQueries(EXPECTED) around each get
        assert self.client.get(url).content.decode().count('class="sheet"') == 1
        assert self.client.get(url + "?games=all").content.decode().count('class="sheet"') == 4

    def test_print_hides_birth_year_and_sex(self):
        # fixture players born 1999
        self.assertNotContains(resp, "1999")
        self.assertNotContains(resp, "Geschlecht")
```

Also: reader without `passcheck.read` gets the denial copy and no player name or pass number on both print routes; foreign game id is 404; anonymous is redirected and signed-in non-staff gets 403 on both routes; a team or player name with `<script>` is escaped; youth gameday without rosters has 12 empty rows per team and no "Kein Passcheck"; with a roster for home only, "Kein Passcheck" appears exactly once, at the away team; a 30-player roster renders all 30 rows; unfinished game shows no "0 : 0".

- [ ] **Step 2: Run and see them fail** — `uv run pytest matchreport/tests/test_report_print.py -v`
- [ ] **Step 3: Implement** views, routes, templates and the three screen buttons.
- [ ] **Step 4: Run** `uv run pytest matchreport -q` — Expected: PASS.
- [ ] **Step 5: Commit** — `feat(matchreport): printable Spielberichtsbogen and Spieltagsbericht`

---

### Task 5: Docs, gates and staging

**Files:**
- Modify: `matchreport/AGENTS.md`, `league_manager/help/content/teams-officials.de.md` (section "Spielberechtigung", near line 36)
- Modify: `docs/topics/planning/README.md`

- [ ] **Step 1:** In `matchreport/AGENTS.md` describe `report_data.py`, the five routes, the access table, and that the wrapper now serves only the officials list and CSV. In the help topic say where the game sheet is and how to save it as PDF. Link this plan in the planning README.
- [ ] **Step 2: Run every gate**

```bash
black --check .
uv run pytest matchreport officials league_manager -q
pytest matchreport --cov=matchreport --cov-branch --cov-report=json
python3 scripts/check_branch_coverage.py --coverage coverage.json --base origin/master --shard python-designer
python3 scripts/check_query_assertions.py --base origin/master
python3 scripts/check_source_size_budget.py --base origin/master
python3 scripts/check_complexity_budget.py --base origin/master
python3 scripts/check_scope_coverage.py
python3 scripts/check_event_literals.py
lint-imports
```

Expected: all pass.

- [ ] **Step 3:** Commit `docs(matchreport): describe the report sheets`, push, open the PR.
- [ ] **Step 4: Staging** (`./container/deploy.sh stage`, ask before deploying). On a finished gameday, in Chrome, Firefox and Safari: each game sheet fits one A4 page with normal rosters, "Alles als PDF" starts every sheet on a new page, table headers repeat on a long roster, assign and unassign return to the game page.
