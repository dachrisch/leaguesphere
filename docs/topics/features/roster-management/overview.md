# Roster management

> **Status:** implemented through Phase R3 of the rev3 plan
> ([roster management plan](../../planning/current/2026-12-01-roster-management-plan.md)).
> The alpha gate (the owner's walkthrough in [cutover.md](./cutover.md#alpha-walkthrough)) and the
> contract step (C, dropping passcheck's old tables) are pending the user's sign-off.

## What it is

Roster management is the team's player list: who plays, with which jersey number, in which
season, when they left and why, their transfer history, and a field-level audit trail of every
change. It is a **Django template app** at `/roster/…` — the on-field verification stays the
React [passcheck](../../../passcheck/AGENTS.md) at `/passcheck/`.

## Where it lives

| Concern | App | URL |
| --- | --- | --- |
| Roster pages, forms, carry-over wizard, transfers, history | `roster` | `/roster/…` |
| Participation + verification objects | `roster` (port) / `passcheck` (API) | `/api/roster/…`, `/api/passcheck/…` |
| Gameday eligibility check (React) | `passcheck` | `/passcheck/…` |

`roster` is a **sibling of `passcheck`** in `.importlinter`: neither imports the other. They
exchange objects two ways:

- **`core.roster_port`** — passcheck asks for roster rows in process (`roster_for_gameday`,
  `player_gamedays`, `set_gameday_selection`). `RosterConfig.ready()` registers the reader; an
  unwired port raises `RosterPortNotRegistered` instead of serving an empty roster.
- **REST** — `/api/roster/team/<team>/gameday/<gameday>/` and
  `/api/roster/player/<id>/gamedays/` for the React app and anything else speaking HTTP.

## Tables

`roster` owns `Player`, `Playerlist`, `PlayerlistGameday`, `PlayerlistTransfer` and
`PlayerHistoryEntry`. passcheck's models of the same name are a **frozen rollback copy** during
the alpha: no new writes, no schema changes, dropped only in Phase C after sign-off.
`sync_roster_from_passcheck` re-seeds roster's tables from them, PK-preserving and
non-destructively (see `roster/legacy_copy.py`).

Two practical consequences of the split, worth knowing before touching a consumer:

- Reverse accessors on the shared models are `roster_*` (`team.roster_entries`,
  `gameday.roster_participations`, `person.roster_players`) so they cannot collide with
  passcheck's defaults.
- Everything that *shows* roster data reads `roster` now: the home page's roster card, the chat
  copilot's team view, the match report's player list, the gameday data hooks
  (`gamedays.service.roster_hooks`), the league export (`access.service.export_league`) and the
  league office's pass-number fix (`access/league_admin.py`). The audit, the three bugs it found
  and the parity harness are in [cutover.md](./cutover.md).

## Behaviour kept from the feature work

- **Season scoping** with the team-rows rule (`roster.service.roster_season_service`): the
  current season is the newest season the team itself appears in — never a league-level guess.
  Legacy rows with a NULL season still resolve by `joined_on` year.
- **Soft delete**: leaving sets `left_on`/`left_reason`; the row stays in the roster, history and
  exports, and can be reactivated.
- **Audit trail**: create/update/leave/reactivate/carry-over append a `PlayerHistoryEntry`
  (field-level old→new, actor, timestamp); the roster page links to `/roster/player/<id>/history/`.
- **Season carry-over wizard**: copies the **active squad** of the last season the team had players
  in — squad members who never took the field included, a player who left listed as *Nicht aktiv*
  with the reason and never copied (copying left rows forward would pile up old players year after
  year). No season picker and no selection: the source is the newest prior season with players, an
  empty registered season is skipped. Players already in the target season are skipped and jersey
  collisions reported instead of renumbered; the table numbers the imports 1..N in jersey order,
  then lists rows already in the target season and leavers unnumbered (leavers with *Nicht aktiv*
  and the reason). Concurrent
  POSTs are serialised on the target season row.
- **URL continuity**: every old `/passcheck/team|player/…` management path answers with a 302 to
  its `/roster/…` twin (302, not 301 — the alpha rollback must stay possible).

## Rollback (alpha)

Alpha parity is checked with `python manage.py roster_parity_check` (snapshot) and
`… --gameday <id>` (the verification read); exit code 1 means drift. The operator's procedure,
the consumer audit and the harness semantics are in [cutover.md](./cutover.md).

1. Point passcheck's verification back at its frozen tables: remove the roster reader
   registration (the port's logged fallback already serves the frozen rows).
2. Stop roster writes (the pages at `/roster/…`); the frozen passcheck rows still hold every
   row as of the cutover.
3. `sync_roster_from_passcheck` re-seeds roster's tables when the rollback ends.

## Out of scope (later phases)

Two-sided transfers (Phase 3), on-the-fly Wechselsperren with visibility rules (4–5), sideline
passes (6), manual bans (7), Wechselschluss §60b (8), pass-number approval (9), the import
connector interface (10). §57, §55 and automatic §16 detection are out of scope entirely.
