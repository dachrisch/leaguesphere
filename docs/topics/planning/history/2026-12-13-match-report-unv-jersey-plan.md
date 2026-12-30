# Jersey numbers of unsportsmanlike conduct on the sheets: fix plan

> **Status:** completed — archived 2026-12-30.

> **For agentic workers:** implement task by task, test first. Spec: finding A1 in the
> [gap analysis](./2026-12-13-match-report-bso-gap-analysis.md). Lands on
> `feat/matchreport-sheets` (#3004).

**Problem:** scorecard v2 takes the numbers of an unsportsmanlike conduct call as free text
and sends no `player`. The text is stored in `GameEvent.payload["unsportsmanlike"]`
(`scorecard_v2/src/components/sheets/penalty/catalogue.ts`, `penaltyEvent`). The report
reads only `TeamLog`, so "Trikotnr." is empty. Found by reading the code; Task 1's first
test reproduces it.

**Approach:** `GameEvent.team_log` links an event to the row it wrote. Read the penalty
events of the gameday in one query and fill the number from the payload when the row has
none. No model, migration or scorecard change.

## Global constraints

- Only `matchreport` changes. `matchreport` may import `gameevents`.
- One query for the gameday, whatever the number of games or penalties.
- A number stored on the row (`TeamLog.player`) wins over the payload.
- The text is user input: template autoescaping only, no `|safe`.
- Sign commits (`git commit -s`), run `black .`.
- Tests: `DJANGO_SETTINGS_MODULE=league_manager.settings.test_sqlite .venv/bin/python -m pytest matchreport -q`
  where no MariaDB test database is available.

## Review focus

1. The payload is missing, is `{}`, or `unsportsmanlike` is not a string: blank cell, no error.
2. The penalty was undone (`TeamLog.isDeleted`): it stays off the sheet.
3. A row written before events were linked (`team_log` is null): blank cell, as today.
4. Scorecard v1 rows with a single number: unchanged.
5. Very long free text: the print table wraps it and no column is pushed off the page.

## Task 1: Fill the number in the report data

**Files:**
- Modify: `matchreport/service/report_data.py` (`PenaltyRow`, `_penalties`, `_penalty_row`, `load_gameday_report`)
- Modify: `matchreport/templates/matchreport/_game_penalties.html`,
  `matchreport/templates/matchreport/print/_game_sheet.html`
- Test: `matchreport/tests/test_report_data.py`, `test_report_pages.py`, `test_report_print.py`

**Interfaces:**
- `PenaltyRow.player: int | None` becomes `PenaltyRow.jersey: str` (`""` when unknown).
- New `_conduct_numbers(gameday) -> dict[int, str]`, keyed by `TeamLog` pk:

```python
GameEvent.objects.filter(
    game__gameday=gameday,
    type=GameEvent.Type.PENALTY,
    team_log__isnull=False,
).values_list("team_log_id", "payload")
```

  Keep only `str` values of `unsportsmanlike`, stripped and non-empty.
- `_penalty_row(log, numbers: dict[int, str]) -> PenaltyRow`.

**Steps:**
- [ ] In `test_report_data.py`, create a penalty `TeamLog` without `player` and a linked
  `GameEvent` (`game`, `seq=1`, `client_id`, `type=GameEvent.Type.PENALTY`, `code` = the
  penalty name, `side="away"`, `source="v2"`, `client_at=timezone.now()`,
  `payload={"unsportsmanlike": "12, 14"}`, `team_log=log`). Assert the row's
  `jersey == "12, 14"`. Run it and see it fail.
- [ ] Add tests: row with `player=9` and a payload gives `"9"`; payload `{}`,
  `{"unsportsmanlike": 5}`, `{"unsportsmanlike": "  "}` give `""`; `player=0` gives `"0"`.
- [ ] Implement, and render `{{ penalty.jersey }}` in both templates.
- [ ] Assert `12, 14` appears on the game page and the game print view.
- [ ] Raise the query-count constants of the report tests by exactly one
  (`GAMEDAY_QUERIES`, `GAME_QUERIES`, `PRINT_QUERIES` and their `NO_TEAMS`, `CHECKED` and
  `DENIED` variants). The existing test that the count does not grow with the games must
  still pass.
- [ ] Commit: `fix(matchreport): show conduct jersey numbers on the game sheet`

## Task 2: Prove the real write path

**Files:**
- Test: `matchreport/tests/test_report_data.py`

- [ ] Submit a penalty through the events endpoint with the helpers in
  `gameevents/tests/api/support.py` (`make_game`, `login`, `post_events`, `sub_id`):
  `{"type": "penalty", "code": "Unsportliches Verhalten Defense", "side": "away",
  "payload": {"yardage": 10, "nextDown": "repeat", "unsportsmanlike": "12 14"}}`.
  Load the report and assert `jersey == "12 14"`. This pins that append keeps the payload
  and links the row.
- [ ] Run the matchreport suite and `scripts/check_query_assertions.py --base origin/master`,
  `scripts/check_app_boundaries.py --root .`, `scripts/check_branch_coverage.py` (shard
  `python-designer`).
- [ ] Commit, and correct nothing else.
