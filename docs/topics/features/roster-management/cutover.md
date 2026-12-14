# Roster cutover — the alpha phase

> **Status:** Phase R3 of the rev3 plan
> ([roster management plan](../../planning/current/2026-12-01-roster-management-plan.md)) is
> implemented, and the **alpha gate is signed off (2026-12-13)**: the independent verification
> passed at tiers 3.1 and 3.3 (static gates, CI, parity on the stage clone, walkthrough team 23 as
> staff). Phase C — dropping passcheck's frozen roster tables — is in progress on
> `feat/roster-c-contract`.

## What the alpha state is

| | |
| --- | --- |
| System of record | `roster` (`roster_player`, `roster_playerlist`, `roster_playerlist_gamedays`, `roster_playerlisttransfer`, `roster_playerhistoryentry`) |
| Frozen rollback copy | passcheck's models of the same five names, no writes, no schema changes |
| Verification read | `core.roster_port` (in process), registered by `RosterConfig.ready()` |
| Object exchange / React | `/api/roster/team/<team>/gameday/<gameday>/`, `/api/roster/player/<id>/gamedays/` |
| Management UI | `/roster/…`; the old `/passcheck/team|player/…` paths answer 302 |
| Re-seed roster from the snapshot | `python manage.py sync_roster_from_passcheck` |

The port is the **single read path for passcheck's verification**: `PasscheckService._roster_rows`
asks `core.roster_port.roster_for_gameday` and only falls back to passcheck's own tables when the
port is unwired — the alpha rollback, logged as a warning. Every other reader is a Django app on
the same or a higher layer and imports `roster.models` (or uses `gamedays.service.roster_hooks`)
directly: the port's dict shape is verification's wire contract, not a general read API, and
routing a page through it would duplicate every field for no separation.

## Consumer audit (R3)

Everything that reads roster data, and where it reads it:

| Consumer | Reads | Path | State |
| --- | --- | --- | --- |
| passcheck verification (`get_roster_with_validation`, the PUT) | players, selection, jerseys | `core.roster_port` read + write | ok |
| Home page roster card (`home/service/cards/providers.py`) | active entries, pending transfers | `roster.models` | ok |
| Chat copilot team view (`league_manager/chat_agent/data_access.py`) | active entries | `roster.models` | ok |
| Match report (`matchreport/service/model_wrapper.py`) | gameday participation | `roster.models.PlayerlistGameday` | ok |
| Gameday exports, touchdown sheet, statistics (`gamedays`) | participation + jerseys | `roster.service.gamedays_hooks` via the registry | ok |
| League export (`access/service/export_league.py`) | roster rows | `roster.*` exported; `person` copied as a referenced global | ok |
| League office pass-number fix (`access/league_admin.py`) | `Player`, `Playerlist` | `roster.models` | **fixed in R3** |
| Identity audit / `--apply` / `--unlink` (`access/service/identity_matching.py`) | roster people per team | `roster.Playerlist` | **fixed in R3** |
| Role seeding (`access/service/seed.py`) | approved transfers | `roster.PlayerlistTransfer` | **fixed in R3** |
| Demo seeds (`seed_demo_data`, `seed_scorecard_demo`) | players, entries, participation | `roster.models` | ok |
| Journey progress (`journey/`, `/api/progress/`) | gamedays, games, scores — **no roster data** | — | n/a |
| Admin (`passcheck/admin.py`) | its own frozen models | passcheck | rollback surface |
| `roster_parity_check` | the frozen snapshot, by model name | `apps.get_model` | harness |

Three of these were real alpha bugs, found because they were still reading the frozen copy:

1. **The pass-number fix wrote the wrong table.** The league office's `PlayerAdmin` registered
   `passcheck.Player`, so a corrected number landed in the frozen copy while verification — and
   every roster page — kept the old one. It now registers `roster.Player`, and the admin URL moved
   with it (`/league-admin/roster/player/<id>/change/`; the old
   `/league-admin/passcheck/player/…` path is gone). One side effect: `tenant_queryset` filters
   through `roster_entries` — the reverse accessor roster's models declare — not `playerlist`.
2. **The identity audit read the frozen roster.** `_roster()` and `unlink_league()` built their
   person list from `passcheck.Playerlist`, so the audit (and the `--apply`/`--unlink` writes)
   worked on the pre-cutover people: a player added since the cutover was invisible, and a person
   removed from the roster still counted.
3. **Role seeding read the frozen transfers.** `transfer_approver` came from
   `passcheck.PlayerlistTransfer`, so a transfer since the cutover did not propose the approving
   league admin.

`roster/tests/test_consumer_audit.py` is the gate: it walks every production module (imports,
`apps.get_model("passcheck", …)` calls and `"passcheck.<model>"` strings — the dynamic forms
`lint-imports` cannot see) and fails on a reference to a frozen roster model outside passcheck.
The **one** allowed file is `access/service/export_league.py`: its exclusion map must name every
model it leaves out, i.e. the frozen copies, until Phase C drops them.

## The parity harness

```bash
python manage.py roster_parity_check                     # snapshot only (fast)
python manage.py roster_parity_check --gameday 933       # + the verification read of one gameday
python manage.py roster_parity_check --season 6 --team 23
python manage.py roster_parity_check --league 4
python manage.py roster_parity_check --all-gamedays      # slow on a full database
python manage.py roster_parity_check --limit 0           # every drift line (default 20 in total)
```

Two layers, both over the **same primary keys** (the copy is PK-preserving):

- **Snapshot** — every returned model, column by column, against roster's row of the same pk.
  A frozen row *missing* from roster, or any differing column, is **drift**. A row only roster has
  is **roster-only**: expected, because roster is the system of record and new writes do not flow
  back into the frozen copy. A model the source schema does not have (today:
  `PlayerHistoryEntry`, which only roster defines) is reported as *no frozen table*, not compared.
- **Read** — for each gameday in scope and each team on it (teams of the games' results and the
  game officials), the port's answer versus the same question asked of the frozen tables:
  roster jersey, jersey worn that day, selection. The port is the path verification takes, so a
  difference is what a pass check would show on the field. Same drift rule: a frozen player the
  port does not answer, or a differing jersey/selection, is drift; a port-only player is
  roster-only.

Exit code **1** on any drift (after printing it), **0** when they agree. `--team` narrows the read
to one team; `--gameday/--season/--league` are exclusive, in that order. An id that matches no
gameday is an error, not a silent empty comparison. An unwired port is an error too — there would
be nothing to compare.

`passcheck/tests/test_roster_port.py` pins the harness to the real thing: the harness's frozen read
must equal `PasscheckService._frozen_roster` (the read the rollback serves), and the REST API's row
must equal the port's row field by field.

## Rollback (alpha)

1. Point verification back at the frozen tables: remove `roster` from `INSTALLED_APPS` (or drop the
   `RosterConfig.ready()` registration). `PasscheckService._roster_rows` logs
   `roster port not registered` and serves `_frozen_roster`.
2. Stop roster writes: take `/roster/…` offline (the pages are the only write surface; the
   verification PUT writes participation through `set_gameday_selection`, which then fails loud —
   the same unwired port).
3. When the rollback ends: `python manage.py sync_roster_from_passcheck` truncates roster's tables
   and re-copies the frozen snapshot in one transaction (PK-preserving; it never writes passcheck).

The frozen copy holds the roster **as of the cutover**; a rollback loses the roster changes made
during the alpha. That is the trade the alpha phase buys, and why sign-off comes before Phase C.

## What Phase C will delete (after sign-off only)- passcheck's `Player`, `Playerlist`, `PlayerlistGameday`, `PlayerlistTransfer` models + tables
  (they have no `PlayerHistoryEntry`), and their admin/migration state;
- `roster/legacy_copy.py`, `sync_roster_from_passcheck`, `roster_parity_check` and
  `test_consumer_audit.py` with it (nothing left to compare or copy). `0002_copy_from_passcheck`
  must carry its own copy loop first (it imports the copier), or a fresh database breaks;
- the drop migration: `RemoveField(Playerlist, "gamedays")` before `DeleteModel(PlayerlistGameday)`
  (the M2M names it as its through model), the other deletes after it, and a dependency on
  `("roster", "0002_copy_from_passcheck")` so a fresh install copies before the source goes;
- the frozen fallbacks in `PasscheckService`; **all 14** `/passcheck/…` 302 redirects and the
  `?season=` fallback, removed outright — owner decision 2026-12-13: no redirect, no shim, the
  parameter was the first version of the season-scoped URL and nobody uses it;
- the leftovers the RC-4 audit found: the 5 dead passcheck roster templates, the roster URL in
  `league_manager/templates/llms.txt` / `llms-full.txt` (`/passcheck/team/{id}/list/` →
  `/roster/team/{id}/list/`), `Allow: /roster/team/` in `robots.txt`, the R3 frozen decoys in
  `access/tests/test_league_admin.py`, the `?season=` cases in `roster/tests/test_player_leave.py`,
  and the frozen half of `passcheck/tests/test_roster_port.py` (the port/API boundary tests stay);
- the export's `_FROZEN_ROSTER` exclusion entries, and
  `access/service/identity_matching.py`'s `get_model` indirection where it exists only to avoid the
  frozen name.

## If Phase C waits for the feature phases and the rollout

The owner may keep the frozen tables until phases 3–10 are implemented and rolled out. Nothing in
those phases needs the passcheck tables gone, and roster is already the system of record, so the
cutover can wait — with three consequences to keep in mind:

- **The rollback decays.** The frozen copy is the roster *as of the cutover*; a rollback months
  later loses every roster change since then. Treat it as an archive, not a rollback, once the alpha
  weeks are over.
- **`sync_roster_from_passcheck` becomes dangerous.** It truncates roster and recopies the frozen
  rows — correct during expand/alpha, destructive afterwards. Do not run it after the cutover.
- **The legacy surface keeps costing rebases**: the fallback, the redirects, the `?season=` read,
  the export labels and the copy tests all stay live until C.


## Alpha walkthrough

Run against a database seeded with the production clone (`admin`/`admin`), in this order. Each step
has one accept criterion; the gate is all of them.

1. **`/roster/team/23/list/season/6/`** (current season) — ~21 rows; each active row has a pencil
   and an *Austreten* link. Accept: pencil + Austreten on the current season.
2. **`/roster/team/23/list/season/5/`** (older season) — the same players, but no pencil and no
   *Austreten*; *Historie* and *Zurückkehren* are still offered. Accept: no edit, no leave,
   history/reactivate present.
3. **`/roster/player/354/leave/season/5/`** — two full-width buttons, *Abbrechen* is
   `btn-secondary`. Accept: the layout, no third action.
4. On that form choose **„Hat das Team gewechselt“** and submit — the transfer form opens and the
   roster row is still active. Accept: nothing was closed.
5. **`/roster/team/23/season/21/carryover/`** — source *Saison 2026*, 19 numbered imports in jersey
   order, then two unnumbered *Nicht aktiv* rows with the German reason label (one `retired`).
   Accept: 19 numbered, 2 unnumbered with a label, no code.
6. Submit the carry-over once, then load the page again — the second visit reports „bereits in
   dieser Saison“ and creates nothing. Accept: no duplicate rows; undo by deleting the season-21
   history rows first, then the season-21 roster rows (scope by season, never by team).
7. **`/help/roster/`** opens the topic, and an empty season shows the carry-over banner instead of
   an empty table. Accept: both render.

The three R3 consumer fixes are visible in the same session: a pass-number change in
`/league-admin/roster/player/<id>/change/` changes what the roster and the pass check show;
`audit_identity_links` reports the post-cutover roster; `seed_roles` proposes a transfer approver
from a transfer made after the cutover.

