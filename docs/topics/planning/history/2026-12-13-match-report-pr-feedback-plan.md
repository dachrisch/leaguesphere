# Match report: PR #3004 review feedback and open items

> **Status:** completed — archived 2026-12-30.

> **For agentic workers:** execute natively (superpowers:executing-plans), one review of the
> whole branch at the end. Test first.

**Goal:** address the review of #3004 and finish the items its description lists as open.

**Spec:** [BSO gap analysis](./2026-12-13-match-report-bso-gap-analysis.md) and the review at
`dba45bc`. Detailed steps for Tasks 2 to 6 are in the two existing plans.

## Global constraints

- Only `matchreport`, its docs and its help text change. No models or migrations.
- Never limit or cut a roster.
- After each layout change the game sheet with 15 players per team still fits one A4 page.
- German copy. Sign commits (`git commit -s`), run `black .`. No force-push.
- Tests: `DJANGO_SETTINGS_MODULE=league_manager.settings.test_sqlite .venv/bin/python -m pytest matchreport -q -p no:warnings`
- Not part of this plan: deploying to stage and the print check there; comments on other PRs.

## Review focus

1. A penalty name or a jersey text the code does not expect: blank, never an error.
2. A long roster plus pass check lines and ejections: nothing cut, closing block stays together.
3. A reader without `passcheck.read` sees no pass check data in any new place.
4. An unfinished game shows no score, half-time score or penalty total without penalties.
5. `?isExtern=1` survives every round trip.

### Task 1: Review nits and documentation

- Assign and unassign links use `next={{ request.get_full_path|urlencode:"" }}`
  (`_game_officials.html`), so `?isExtern=1` survives.
- `GameReport.status_label -> str`: `"Entwurf"` for `Gameinfo.STATUS_DRAFT`, else the stored
  status. Used in `print/_game_sheet.html`, `print/_gameday_sheet.html` and
  `_gameday_games.html`/`_game_score.html` through `_status.html`.
- Penalty totals by team stay keyed by name: `Team.description` is unique (migration 0016).
- Lent players of a lender that plays itself: document in `matchreport/AGENTS.md`. Nothing
  records who was lent, so they cannot be listed under the borrower.
- TODO naming #2925 at the `passcheck.models` imports of `service/report_data.py` and
  `tests/report_fixtures.py`.

- [ ] Failing tests, implement, commit.

### Task 2: Conduct jersey numbers

[Jersey plan](./2026-12-13-match-report-unv-jersey-plan.md), both tasks.

### Task 3: Penalty total per team

[Existing data plan](./2026-12-13-match-report-bso-existing-data-plan.md), Task 1.

### Task 4: Half-time score in the gameday results

Existing data plan, Task 2.

### Task 5: Pass check entry on the game sheet

Existing data plan, Task 3.

### Task 6: Ejections

Existing data plan, Task 4.

### Task 7: Gates, pull request and review replies

- [ ] `black --check .`, matchreport and help tests, the repo's `scripts/check_*` gates for a
  Python change.
- [ ] Update the planning index, gap analysis and help text; push.
- [ ] Title `feat(matchreport): gameday report and printable sheets per game`; update the
  description (open items, #3008 in the collision table, merge #3004 before #2925, lent
  player limit).
- [ ] Reply in each review thread on #3004.
