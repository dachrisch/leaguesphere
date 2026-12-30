# Show the data we already have on the sheets (BSO): plan

> **Status:** completed — archived 2026-12-30.

> **For agentic workers:** implement task by task, test first. Spec: findings A2 to A5 in
> the [gap analysis](./2026-12-13-match-report-bso-gap-analysis.md). Lands on
> `feat/matchreport-sheets` (#3004), **after** the
> [jersey number fix](./2026-12-13-match-report-unv-jersey-plan.md), which Task 4 builds on.

**Goal:** close the BSO gaps that need no new data.

## Global constraints

- Only `matchreport` changes. No models, migrations or scorecard changes.
- No new query: every value is already loaded (the sport catalogue is a packaged file).
- Unfinished games keep blank scores; counts follow the existing rule
  (`game.is_completed or game.penalties`).
- Pass check data only with `passcheck.read`.
- After each task the game sheet with 15 players per team still fits one A4 page. Check with
  headless Chrome `--print-to-pdf` and `pdfinfo`, not by eye.
- Never limit or cut a roster: leagues may allow more than 15 players.
- German copy. Sign commits, run `black .`.

## Review focus

1. A team with several pass check entries: all are listed, oldest first.
2. A long pass check note: wraps, loses nothing.
3. A penalty name the catalogue does not know (older configuration): not marked, no error.
4. The same number twice in one unsportsmanlike entry counts once.
5. The same number on both teams must not add up to an ejection.

## Task 1: Penalty total per team (§ 105.1)

**Files:** `service/report_data.py` (`TeamSide`), `templates/matchreport/_game_score.html`,
`print/_game_sheet.html`; tests `test_report_data.py`, `test_report_pages.py`, `test_report_print.py`.

- `TeamSide.penalties_total -> int` = `penalties_fh + penalties_sh`.
- Column "Strafen gesamt" after "Strafen 2. HZ" on screen and print, blank under the same
  condition as its neighbours, with `data-penalties="home-total"` / `"away-total"`.

- [ ] Failing tests (1 + 1 gives 2; unfinished game without penalties is blank), implement, commit.

## Task 2: Half-time score in the gameday results (§ 106)

**Files:** `templates/matchreport/_gameday_games.html`, `print/_gameday_sheet.html`; tests
`test_report_pages.py`, `test_report_print.py`.

- Column "Halbzeit" after the result, `"{home.fh} : {away.fh}"`, only when `game.is_completed`.
  Raise the empty-state `colspan` with it.

- [ ] Failing tests (fixture game shows `13 : 6`; unfinished game is blank), implement, commit.

## Task 3: Pass check entry on the game sheet (§ 102.2, 102.3)

**Files:** `service/report_data.py` (`PasscheckRow`, `_passchecks`, new
`GamedayReport.passchecks_of`), `views.py` (`_sides`), `_game_rosters.html`,
`print/_game_sheet.html`; tests as above.

- `PasscheckRow.team_id: int`; `GamedayReport.passchecks_of(team_id: int | None) -> list[PasscheckRow]`.
- Under each roster: `Passcheck: <d.m.Y H:i>, <official_name>`, then `Notiz: <note>` if set.
  Nothing when there is no entry. The account name stays on the gameday sheet only.

- [ ] Failing tests: the home roster shows `Schmidt` and `nachgereicht`, the away roster
  neither; a reader without `passcheck.read` sees neither. Implement, check the page fit, commit.

## Task 4: Ejections (§ 126)

**Files:** `service/report_data.py`, `_game_penalties.html`, `print/_game_sheet.html`; tests as above.

- Names of ejecting penalties: `penalty_rows()` from `gameevents.service.rules`, rows with
  `"disqualification": True`. Names of conduct penalties: rows with `"short": "UNV"`.
- `GameReport.ejections -> list[Ejection(team: str, jersey: str, reason: str)]`:
  - each penalty with an ejecting name, `reason` = that name;
  - each number that appears in two or more conduct entries of one team in one game,
    `reason` = `"Zweites Unsportliches Verhalten"`. Numbers are `\d+` matches from 0 to 99
    in `PenaltyRow.jersey`, counted once per entry.
- Sheet section "Platzverweise" after "Strafen": Team, Trikotnr., Grund, Begründung
  (empty for the Referee to fill in, the BSO requires it). The print view always has the
  section, with two blank rows when there is none; the screen shows it only when not empty.

- [ ] Failing tests: a disqualification is listed; two conduct entries naming 12 list 12
  once; the same number on different teams lists nothing; an unknown name is ignored.
  Implement, check the page fit, commit.
