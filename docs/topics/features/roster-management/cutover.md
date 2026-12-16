# Roster cutover — alpha and contract (completed)

> **Status:** the cutover is complete. Phase R3
> ([plan](../../planning/current/2026-12-01-roster-management-plan.md)) shipped the parity harness
> and the consumer audit, the owner signed the **alpha** off on 2026-12-13 (independent
> verification at tiers 3.1 and 3.3: static gates, CI, parity on the stage clone, walkthrough team
> 23 as staff), and **Phase C** dropped passcheck's frozen tables the same day. This file is the
> record of how it was verified and what was removed; the harness, the copy command and the
> rollback no longer exist.

## The state it left

| | |
| --- | --- |
| System of record | `roster` (`roster_player`, `roster_playerlist`, `roster_playerlist_gamedays`, `roster_playerlisttransfer`, `roster_playerhistoryentry`) |
| Former rollback copy | passcheck's four models and tables — **dropped** (`passcheck/migrations/0011_drop_frozen_roster.py`) |
| Verification read | `core.roster_port` (in process), registered by `RosterConfig.ready()`; an unwired port fails loud |
| Object exchange / React | `/api/roster/team/<team>/gameday/<gameday>/`, `/api/roster/player/<id>/gamedays/` |
| Management UI | `/roster/…` — the season is a path segment; the old `/passcheck/…` paths are gone |
| Guard | `roster/tests/test_contract.py`: the former models must not resolve, and no production module may name them |

The port is the **single read path for passcheck's verification**. Every other reader is a Django
app on the same or a higher layer and imports `roster.models` (or uses
`gamedays.service.roster_hooks`) directly: the port's dict shape is verification's wire contract,
not a general read API, and routing a page through it would duplicate every field for no
separation.

## Consumer audit (R3)

Everything that reads roster data, and where it reads it:

| Consumer | Reads | Path |
| --- | --- | --- |
| passcheck verification (`get_roster_with_validation`, the PUT) | players, selection, jerseys | `core.roster_port` read + write |
| Home page roster card (`home/service/cards/providers.py`) | active entries, pending transfers | `roster.models` |
| Chat copilot team view (`league_manager/chat_agent/data_access.py`) | active entries | `roster.models` |
| Match report (`matchreport/service/model_wrapper.py`) | gameday participation | `roster.models.PlayerlistGameday` |
| Gameday exports, touchdown sheet, statistics (`gamedays`) | participation + jerseys | `roster.service.gamedays_hooks` via the registry |
| League export (`access/service/export_league.py`) | roster rows | `roster.*` exported; `person` copied as a referenced global |
| League office pass-number fix (`access/league_admin.py`) | `Player`, `Playerlist` | `roster.models` (fixed in R3) |
| Identity audit / `--apply` / `--unlink` (`access/service/identity_matching.py`) | roster people per team | `roster.Playerlist` (fixed in R3) |
| Role seeding (`access/service/seed.py`) | approved transfers | `roster.PlayerlistTransfer` (fixed in R3) |
| Demo seeds (`seed_demo_data`, `seed_scorecard_demo`) | players, entries, participation | `roster.models` |
| Journey progress (`journey/`, `/api/progress/`) | gamedays, games, scores — **no roster data** | — |

Three of these were real alpha bugs, found because they were still reading the frozen copy:

1. **The pass-number fix wrote the wrong table.** The league office's `PlayerAdmin` registered
   `passcheck.Player`, so a corrected number landed in the frozen copy while verification — and
   every roster page — kept the old one. It now registers `roster.Player`, and the admin URL moved
   with it (`/league-admin/roster/player/<id>/change/`).
2. **The identity audit read the frozen roster**, so a player added since the cutover was
   invisible to `--apply`/`--unlink`.
3. **Role seeding read the frozen transfers**, so a transfer since the cutover did not propose the
   approving league admin.

## The parity harness (deleted with the tables it compared)

`python manage.py roster_parity_check` existed for the alpha. Two layers over the same primary
keys (the copy was PK-preserving):

- **Snapshot** — every frozen row present in roster and equal, column by column. A row roster lost
  or changed was drift; a row only roster had was *roster-only* (expected alpha writes). A model
  the source schema did not have (`PlayerHistoryEntry` lived only in roster) was reported as *no
  frozen table*.
- **Read** — for a gameday/season/league, per gameday and team (game results and officials), the
  answer through `core.roster_port` against the same question asked of the frozen tables: roster
  jersey, jersey worn that day, selection.

Exit 1 on drift. `passcheck/tests/test_roster_port.py` pinned the harness's frozen read to
`PasscheckService._frozen_roster` (the read the rollback served) and the REST row to the port row.

The evidence it produced is in coordination issue #3036: on the stage clone, `--gameday 632` and
`--league 4` answered 0 missing, 0 roster-only, 0 drifted reads, with 14012/14012 Player rows.
On the owner's working clone, three `left_on` differences were accepted as alpha writes (RC-5b).

## Rollback (historical — no longer available)

1. Point verification back at the frozen tables: remove `roster` from `INSTALLED_APPS` (or drop the
   `RosterConfig.ready()` registration). The old `_roster_rows` logged and served `_frozen_roster`.
2. Stop roster writes (the `/roster/…` pages); the frozen rows held the roster as of the cutover.
3. `python manage.py sync_roster_from_passcheck` re-seeded roster when the rollback ended.

The trade was explicit: the frozen copy held the roster **as of the cutover**, so a rollback lost
the alpha's roster changes. That is why the sign-off came first, and why the command and the copy
are gone now.

## What Phase C removed (done 2026-12-13)

- passcheck's `Player`, `Playerlist`, `PlayerlistGameday`, `PlayerlistTransfer` models + tables,
  their admin registrations and test factories;
- `roster/legacy_copy.py`, `sync_roster_from_passcheck`, `roster_parity_check` and the R3
  `test_consumer_audit.py` (replaced by the slimmer `test_contract.py`). `0002_copy_from_passcheck`
  carries its own frozen copy loop first — a migration must never import evolving app code;
- the drop migration: `RemoveField(Playerlist, "gamedays")` before `DeleteModel(PlayerlistGameday)`
  (the M2M names it as its through model), the children before `Playerlist` and `Player` last, and a
  dependency on `("roster", "0002_copy_from_passcheck")` so a fresh install copies before the
  source goes;
- the frozen fallback in `PasscheckService`; **all 14** `/passcheck/…` 302 redirects and the
  `?season=` fallback, removed outright (owner decision 2026-12-13: no redirect, no shim);
- the leftovers the RC-4 audit found: the 5 dead passcheck roster templates, the roster URL in
  `league_manager/templates/llms.txt` / `llms-full.txt` (`/passcheck/team/{id}/list/` →
  `/roster/team/{id}/list/`), `Allow: /roster/team/` in `robots.txt`, the R3 frozen decoys in
  `access/tests/test_league_admin.py`, the `?season=` cases in
  `roster/tests/test_player_leave.py`, and the frozen half of
  `passcheck/tests/test_roster_port.py` (the port/API boundary tests stay);
- the export's `_FROZEN_ROSTER` exclusion entries.

## Alpha walkthrough (performed 2026-12-13)

Performed on the stage clone as staff (team 23, `admin`-level account), with the results recorded
in #3036 (RC-3): current-season pencil + *Austreten*, older season without them but with history
and *Reaktivieren*, the two-button leave form, team-change opening the transfer form without
closing the row, the carry-over preview (19 numbered imports in jersey order + 2 unnumbered
*Nicht aktiv* with the German reason label), a deliberate submit followed by the idempotent
"bereits in dieser Saison" report, `/help/roster/`, and the empty-season banner.
