# roster/ — AGENTS.md

> Module guide. For repo-wide commands, testing setup, and deployment policy see the
> [root AGENTS.md](../AGENTS.md).

## Purpose

The **roster domain**: players, roster entries per team and season, gameday participation,
transfers, and the player's history. It owns the roster tables and (from Phase R2) the whole
management UI under `/roster/…`.

## Role in the system

`roster` is a **sibling of `passcheck`** in `.importlinter` (`passcheck | roster | officials`).
Neither imports the other; both import `gamedays`, `league_table` and `core` downward.

- **passcheck** keeps verification: `PasscheckVerification`, `EligibilityRule`,
  `TeamRelationship`, the eligibility engine and the on-site React app. It reads roster data
  through `core/roster_port.py` (registered by roster in `AppConfig.ready()`), never by import.
- **roster** exposes the same objects over its REST API (`/api/roster/…`) for the React app and
  for object exchange.

### Cutover state (read this before touching the models)

rev3 delivers via **expand → migrate → alpha → contract**:

| Phase | What it does | State |
| --- | --- | --- |
| R1 | `roster` app + owned tables + non-destructive PK-preserving copy from passcheck | done |
| R2 | management views/forms/templates move here; `core/roster_port.py` + REST API | done |
| R3 | alpha parity harness + consumer audit | done |
| alpha gate | human sign-off on the full flow | pending |
| C | drop passcheck's old roster tables | **forbidden before sign-off** |

During alpha, **passcheck's roster tables are frozen**: no new writes, no schema changes, and
nothing in this app may drop them. `sync_roster_from_passcheck` re-copies the domain into
roster's tables and never writes to passcheck.

## Key files

- `models.py` — `Player`, `Playerlist`, `PlayerlistGameday`, `PlayerlistTransfer`,
  `PlayerHistoryEntry`. Tables are `roster_*`; constraint names carry the `roster_` prefix
  because SQLite keeps index names per database, not per table.
- `legacy_copy.py` — the one implementation of the passcheck → roster copy (shared by the data
  migration and the command). Specified by model *name* so no import edge is created.
- `migrations/0001_initial.py` — creates the tables. `0002_copy_from_passcheck.py` — the copy
  (re-runnable, reversible, leaves passcheck untouched).
- `management/commands/sync_roster_from_passcheck.py` — truncate roster + recopy, in one
  transaction.
- `management/commands/roster_parity_check.py` — the alpha gate's evidence: snapshot parity of the
  five copied models and the verification read of a gameday/season/league through
  `core.roster_port`, exit 1 on drift. `tests/test_consumer_audit.py` is the gate against a reader
  that still touches passcheck's frozen tables. Both go away in Phase C.
- `urls.py` — mounts `/roster/…`. A player action scoped to a season carries it as a path
  segment (`/roster/player/<id>/leave/season/<season>/`), not a query parameter: it is the address
  people copy. The bare route stays for a row without a season, and `?season=` is still read so
  older links and the `/passcheck/…` redirects land on the right season.

## Domain rules the UI depends on

- **A season's roster is who played it**: rows *tagged* with the season, rows that took part in a
  gameday of that season, and legacy NULL rows joined that year. The participation term keeps a
  long-serving player visible on later seasons (their row is tagged with the season they *joined*).
- **The season selector offers registered seasons only** (`SeasonLeagueTeam`). Making an old
  roster reachable is a data fix, not a rule change (decision 1A).
- **The carry-over copies the active squad, no selection**: the rows of the source season plus
  the rows that played it (a squad member on holiday is still in the squad), and **never a player
  who left** — copying left rows forward piles up old players year after year. Bringing a player
  back means reactivating them in the season where they left. The source is the last season the
  team had players in (no picker; an empty registration is skipped). The wizard lists the whole
  squad: imports numbered 1..N in jersey order, then rows already in the target season unnumbered,
  then leavers unnumbered with *Nicht aktiv* and the reason label — the numbered block is exactly
  what the button copies.
- **A team change is a transfer**: choosing "Hat das Team gewechselt" on the leave form opens the
  transfer form instead of closing the row. A transfer closes the giving row with
  `left_reason="team_change"`, and reactivating such a row refuses while an **approved transfer**
  exists (trade the player back). A team-change leave *without* a transfer can be reactivated.


## Conventions & gotchas

- **Never** import `passcheck` here and never import `roster` from passcheck; `lint-imports`
  blocks it. Use the core port or the REST API.
- The copy is transitional. Phase C deletes `legacy_copy.py` and its command together with
  passcheck's tables; do not build new features on it.
- `Playerlist.season` stays nullable forever: rows that predate the season cannot be guessed.
  The team-rows season rule (moved here in R2) is the resolver.
- Every DB-touching test asserts a query count (`assertNumQueries`); the changed-test gate is
  enforced by `scripts/check_query_assertions.py`.
- New models need a row in `scripts/tenancy_matrix.txt` or `check_tenancy_coverage.py` fails.

## Tests

```bash
cd leaguesphere && pytest roster -v          # backend (uses the local test DB)
python3 scripts/check_app_boundaries.py --root .
pip install import-linter==2.17 && lint-imports   # roster ∦ passcheck
```

## CI scope (scoped CI)

Changes here run: **python-designer backend shard (`pytest roster/tests/`) + image builds** —
roster rides with passcheck, its sibling. Scoping details:
[Scoped CI](../docs/topics/deployment/scoped-ci.md).
