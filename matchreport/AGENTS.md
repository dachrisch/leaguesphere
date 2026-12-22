# matchreport/ — AGENTS.md

> Module guide. For repo-wide commands, testing setup, and deployment policy see the [root AGENTS.md](../AGENTS.md).

## Purpose
Generates **match reports**: the *Spieltagsbericht* (gameday summary), one
*Spielberichtsbogen* per game in the style of the AFVD sheet, and A4 print views of
both, saved as PDF from the browser. Design:
[match report sheets](../docs/topics/planning/current/2026-12-12-match-report-sheets-design.md).

## Role in the system
A thin **service/reporting app** with no models of its own. It reads data owned by
[gamedays](../gamedays/AGENTS.md), `passcheck` and [officials](../officials/AGENTS.md)
and renders it into report templates.

## Key files
- `service/report_data.py` — read model behind the five report pages (start here).
  `load_gameday_report(gameday, rosters=...)` returns a `GamedayReport` of dataclasses,
  one query per table whatever the number of games. With `rosters=False` it queries no
  player data or pass-check entries. A team name is the name valid on the gameday date
  (#3266, `team_name_as_of`), except the pass-check entry's team (`Team.name` as of that date).
- `service/licenses.py` — licence lookup shared by `report_data.py` and the wrapper.
- `service/model_wrapper.py` — pandas wrapper, now serving only the officials team list
  (via `service/officiated_games_service.py`) and the pass-check player CSV (via
  `service/matchreport_service.py`). The report pages do not use it.
- `service/gameday_list_csv_service.py` — builds the gameday-list CSV export (one row per game;
  see the "download" button next to the Season/League selector).
- `views.py`, `urls.py`, `authz.py` — routing and access.
- `templates/matchreport/` — `gameday_detail.html` and `game_detail.html` with their
  `_*.html` partials; `print/` is standalone HTML that does not extend the site's `base.html`.
- `menu.py`, `constants.py` — navigation entry and shared constants.

## Routes (under `/matchreport/`)
| Route | Page |
|---|---|
| `gameday/<pk>/` | Spieltagsbericht |
| `gameday/<pk>/game/<game_pk>/` | Spielberichtsbogen of one game, with assign/unassign |
| `gameday/<pk>/print/` | print: gameday sheet |
| `gameday/<pk>/print/?games=all` | print: gameday sheet and every game sheet |
| `gameday/<pk>/game/<game_pk>/print/` | print: one game sheet |

`?isExtern=1` drops the site header on the screen pages. The gameday list, its referee
CSV export and the pass-check CSV download have their own routes in `urls.py`.

## Access
| Content | Decision |
|---|---|
| Every page and print view | `matchreport.read` on the gameday |
| Player names, pass numbers, roster size, pass-check entries and CSV | `passcheck.read` |
| Assign and unassign actions | `officials.read_unmasked` |
| Officials and captain names | visible to report readers |
| Own name of a linked official entered without one | `officials.read_unmasked` |

While the areas are switched off, each decision is `is_staff`. An anonymous user is
redirected to the login; a signed-in user without the right gets 403. A `game_pk`
that does not belong to the gameday answers 404.

## Conventions & gotchas
- The printed game sheet carries empty fields the BSO asks for and LeagueSphere has no data
  for (initials, objections). The "A" column is filled from the Phase 11 markers on screen
  and in print (A, J, 2 order, e.g. "AJ2"; 2 only for a lender in the displayed team's
  `lower_teams`). Checked sideline presences from passcheck fill the per-team
  **Sideline-Personal** table on screen and in print (`side.sideline`, name + pass number +
  role, unchecked entries omitted). On screen the sideline table sits directly below the
  Kader table (roster-styled `card-body p-0 mt-2`, white background, full width) with a
  selected-count badge behind the heading; the Passcheck/Notiz card footer follows below both
  tables. All screen tables use `#` as the first column and team headings show a player-count
  badge. In print the **Sideline-Personal** table also sits below the Kader table with a
  small margin, uses `#` as first column and always ends with two empty rows for manual
  additions; the print sheet has no count badges. It is laid out to fit one A4 page with 15
  players per team; check with a printed PDF after changing `print/`.
- No `models.py` — all data comes from gamedays; do not add domain models here, extend
  `service/report_data.py` instead.
- Reporting logic belongs in `service/`, presentation in `templates/`.
- A player lent by a partner team is stored under the lending team. `report_data.py`
  lists them under the playing team via `TeamRelationship`, as the relationships are today.
  A lent player appears under every borrowing team that plays that day, because the
  passcheck does not record whom they played for.
  **Limitation:** if the lending team plays that day too, its lent players stay on its
  own sheets and are missing on the borrower's: nothing tells them apart from the
  lender's own players. Fixing this needs the borrower stored with the roster entry.
- Scores and times on screen and paper stay blank until a game is `beendet`; penalty
  counts too, unless the game already has penalties.
- A team is warned about a missing pass-check only once one of its games has begun (status
  other than `DRAFT` or `Geplant`) and another team has a roster.
- `report_data.py` and the gameday list call
  [officials](../officials/AGENTS.md)`/service/officials_compliance_service.py` for the
  officials-compliance check (violation badges/counts, the "only violations" filter). That
  service itself reads `league_table.LeagueSeasonConfig`, so this app has a real (if one-way)
  dependency on both `officials` and `league_table`.

## Tests
```bash
cd leaguesphere && pytest matchreport
```


## CI scope (scoped CI)

Changes here run: **python-designer shard (pytest matchreport/tests/).** Scoping details: [Scoped CI](../docs/topics/deployment/scoped-ci.md).
