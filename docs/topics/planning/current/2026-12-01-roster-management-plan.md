# Roster Management Implementation Plan (rev3.1, 2026-12-16)

> **Status:** Approved direction, delivered through the contract. rev3 switched from "evolve
> passcheck in place" (rev2) to **a new `roster` domain app that OWNS the roster tables**, via a
> non-destructive expand → migrate → alpha → contract. User decision 2026-12-10: "go for the hard
> part: roster to own the tables … leave the tables in passcheck for now … migration without
> deleting … after an alpha phase … we delete the tables."
> **Cutover state (2026-12-13):** R1–R3, the alpha gate and **Phase C are done** — passcheck no
> longer has roster tables; phases 3–10 build on `roster` alone, while Phase 11 also extends
> `passcheck.TeamRelationship` (`lower_teams`), because team/Verein data stays passcheck-owned.
> **Update (2026-12-16, rev3.1):** Phase 11 added, integrating the Spielberichtsbogen markers
> A / 2 / J from [#3035](https://github.com/dachrisch/leaguesphere/issues/3035); see Phase 11
> and decision 25.
> **Baseline:** master `51f1f2be6`. The rev2 phases 1–2 lived on `feat/roster-phase-1`
> (`c39925f94`) and `feat/roster-phase-2` (`2db9b7a40`); they were the SOURCE for relocation, and
> both branches (and the worktree) are retired.
> **Origin:** https://github.com/dachrisch/leaguesphere.git
> **Supersedes:** rev2 (`.opencode/plan` + repo `c54255c24`/`d93daee6a`). On agent switch,
> replace `docs/topics/planning/current/2026-12-01-roster-management-plan.md` with this file.
> **Companion:** RBAC plans (`2026-12-08-multi-tenant-rbac-overview.md`). roster consumes
> `core.authz`/`access.actions`; it does not re-implement RBAC R3/R5 wiring.

> **For agentic workers:** REQUIRED SUB-SKILL `superpowers:subagent-driven-development`
> (or `executing-plans`). Checkbox steps. One `gh stack` layer per phase. The implementing
> agent is paused awaiting phase-2 approval; rev3 redirects it — do NOT merge phases 1–2 into
> passcheck permanently; relocate them into `roster` (Phase R2).

**Goal:** A `roster` domain app that owns the roster tables (players, roster entries,
participation, transfers, history, bans, sideline, sheet markers, pass-number, notifications) and
the whole management UI, exchanging objects with `passcheck` (verification) through a defined
API/port.
passcheck's old roster tables stay frozen during an alpha phase for rollback and are dropped
only after the user signs off.

**Architecture (expand → migrate → alpha → contract):**
1. **Expand** — create `roster` with its own models/tables mirroring the roster domain.
2. **Migrate** — copy passcheck's roster data into roster's tables, PK-preserving,
   non-destructive (passcheck tables untouched).
3. **Alpha** — roster is the system of record; passcheck verification reads roster through a
   `core` port + REST API; passcheck's old tables are a frozen rollback snapshot; a parity
   harness compares the two.
4. **Contract** — after user alpha sign-off, drop passcheck's old roster models/tables.

**Layer law (`.importlinter`):** `roster` is a **sibling of `passcheck`** (`passcheck | roster |
officials`). Neither imports the other. Both import `gamedays`, `league_table`, `core`
(downward). The cross-app boundary is a **`core` port** (roster registers, passcheck calls) plus
roster's **REST API** — the same sanctioned pattern as `core.authz`. In-process port beats
self-HTTP in a monolith; the REST API serves the React app and is the object-exchange contract.
`matchreport` sits above both siblings and reads roster rows plus `passcheck.TeamRelationship`
directly, so the Phase 11 sheet markers need no new cross-app edge.

**Tech Stack:** Django, templates + crispy forms, React/TS (`passcheck/` React app stays;
`ls-client` generated types), pytest + query assertions, vitest.

---

## 1. Why a separate app that owns the tables

RBAC R3-5/R5-2 edit `passcheck/views.py`, `passcheck/service/*`, `passcheck/api/*` in parallel.
Evolving the roster feature in those same files collides PR-for-PR. A `roster` app moves all
feature code out of passcheck's blast radius. Owning the tables (not just the views) makes
roster the true system of record and lets passcheck shrink to verification. The non-destructive
migration + alpha + contract gives a rollback net while the cutover is proven.

**Implemented phases 1–2 (relocation source, all currently in passcheck):**
- Models/migrations 0010–0012: `Playerlist.left_reason`, `Playerlist.season` (+backfill),
  `PlayerHistoryEntry`.
- Services: `history_service`, `roster_authz` (all `decide()` wrappers), `roster_season_service`
  (team-rows season rule — keep it), `season_carryover_service`.
- Views/forms/templates/urls/tests: `RosterView`, `RosterSeasonView`, `RosterYearRedirectView`,
  `SeasonCarryoverView`, `PlayerlistCreate/Update/Delete/Leave/Reactivate/History/Transfer`,
  `TransferListView`, `PasscheckPlayerGamesList` (+~2,400 test lines).
- Docs `features/roster-management/overview.md`; tenancy matrix entry.

---

## 2. Decisions (rev3)

1–17 carry over from rev2 (two-sided transfers D26, on-the-fly bans §59/§60a/§60b/§62,
sideline, history, email/import interfaces, out-of-scope list). rev3 changes:
18. **Permissions** via `core.authz.decide` (unchanged); the authz touchpoint splits — roster
    owns `roster.*`/`transfer.*`, passcheck keeps `passcheck.run` + `_may_write_roster`.
19. **Two-sided transfers** (D26). Amended by the owner decision 2026-12-16: only the
    Liga-Admin completes a transfer (the receiving manager no longer accepts, but may still
    reject), and for the §60a ban youth means 19 and younger (RC-9(a)).
20. **(NEW) roster OWNS the roster tables.** New app `roster`, sibling of passcheck. Domain
    models duplicated into roster with their own tables; data copied PK-preserving;
    passcheck tables frozen during alpha, dropped at contract.
21. **(NEW) Non-destructive cutover.** Expand → migrate (copy, no drop) → alpha (parity +
    rollback) → contract (drop passcheck old tables) gated on user sign-off.
22. **(NEW) Boundary = core port + REST API.** `core/roster_port.py` defines the read interface
    passcheck needs; roster registers its implementation in `AppConfig.ready()`; passcheck calls
    the port. roster also exposes REST (`/api/roster/…`) for the React app / object exchange.
    No self-HTTP for backend-to-backend.
23. **(NEW) Season rule** = the implemented team-rows rule (`roster_season_service`), superseding
    rev2 #3's league-level delegation.
24. **(NEW) URL continuity.** Management moves to `/roster/…`; old `/passcheck/team/…`,
    `/passcheck/player/…` management paths redirect. passcheck's React app + verification API
    stay at `/passcheck/…`.
25. **(NEW 2026-12-16) Spielberichtsbogen markers A / 2 / J (#3035).** The printed "A" column
    is stored data, not derived: `roster.Player` carries two pass-level flags —
    `foreigner_marker` for the A marker (§68/§98; the §68 No. 3/4 exceptions are handled by
    leaving it off) and `has_youth_pass` for the J marker (§16/§98; never derived from the year
    of birth). `passcheck.TeamRelationship` gains an explicit `lower_teams` relation so a
    partner team can be marked as a lower team of the same Verein. Invariant:
    `lower_teams ⊆ additional_teams` (only the row's *direct* partners move borrowed rows, so
    they are the only teams that can produce a "2"), and `lower_teams` never becomes an input
    to `club_groups` / the §59 classifier. A borrowed player gets the "2" marker (§55/§98) only
    when the lender team is in the displayed team's `lower_teams`. Staff/`LEAGUE_ADMIN` maintain
    the markers at league scope; team managers set them while creating a player and request later pass-number/marker changes through the approved change request (Phase 9); changes enter the player history. The
    real league-admin surface is `access/league_admin.py` (`PlayerAdmin` fields and
    `TeamRelationshipAdmin` `lower_teams` field, queryset and guard), not only the is_staff
    `/admin/` registrations. The game sheet fills its existing "A" column on screen and print.
    The §69/§55 count limits are a later check on top of the stored markers, not a hard block in
    this phase.

---

## 3. Target model ownership

### `roster.models` (NEW tables, mirror + extend the domain)

```python
class Player(models.Model):            # roster_player
    person = FK(gamedays.Person, CASCADE)
    pass_number = CharField(20, validators=[integer_validator])
    foreigner_marker = BooleanField(default=False)   # "A" on the Spielberichtsbogen (§68/§98)
    has_youth_pass = BooleanField(default=False)     # "J" (§16/§98; not derived from birth year)

class Playerlist(models.Model):        # roster_playerlist
    team = FK(gamedays.Team, DO_NOTHING)
    player = FK(Player, CASCADE)
    jersey_number = IntegerField(null=True)
    joined_on = DateField(default=date.today)
    left_on = DateField(null=True, blank=True)
    left_reason = CharField(20, choices=LEFT_REASON_CHOICES, blank=True, default="")
    season = FK(gamedays.Season, PROTECT, null=True, blank=True, related_name="roster_entries")
    sideline_role = FK("SidelineRole", PROTECT, null=True, blank=True, related_name="roster_entries")
    gamedays = M2M(gamedays.Gameday, through="PlayerlistGameday")
    # constraints: unique_team_jersey_number (left_on null, jersey not null), jersey 0..99

class PlayerlistGameday(models.Model): # roster_playerlist_gamedays
    playerlist = FK(Playerlist, CASCADE); gameday = FK(gamedays.Gameday, CASCADE)
    gameday_jersey = IntegerField()    # check 0..99

class PlayerlistTransfer(models.Model):# roster_playerlisttransfer  (two-sided, rev2 §4.1)
    created_at, current_team=FK(Playerlist), new_team=FK(gamedays.Team),
    approved_by, approval_date, status, note,
    season, initiated_by, team_confirmed_at, release_note,
    accepted_by, accepted_at, acceptance_note, hardship_note

class PlayerHistoryEntry(models.Model):# roster_playerhistoryentry  (rev2 §4.1, append-only)
    player=FK(Player), playerlist=FK(Playerlist, SET_NULL null), actor=FK(User, SET_NULL null),
    action, changes=JSON, note, created_at; ordering -created_at

class PlayerBan(models.Model): ...           # rev2 §4.1
class SidelineRole(models.Model): ...         # rev2 §4.1 (managed list + seed)
class SidelinePresence(models.Model): ...     # rev2 §4.1
class PassNumberChangeRequest(models.Model): ...  # rev2 §4.1
class NotificationRecord(models.Model): ...   # rev2 §4.1
```

### `passcheck` during alpha (frozen counterparts)

Keeps its existing `Player`, `Playerlist`, `PlayerlistGameday`, `PlayerlistTransfer`,
`PlayerHistoryEntry` models + tables **unchanged and frozen** (no new writes). Keeps
`PasscheckVerification`, `EligibilityRule`, `TeamRelationship`, the eligibility engine, the React
app, and `PasscheckRosterAPIView`. Verification reads roster data through the **core port**.
At contract these old roster models/tables are removed. Phase 11 extends
`TeamRelationship` with an explicit `lower_teams` relation (a subset of the row's direct
`additional_teams`: same-Verein partner teams that are lower teams of this team) so the sheet's
"2" marker is deliberate league data, not a league order guess; passcheck keeps ownership of
team relationships, and `lower_teams` never feeds `club_groups` / §59 classification.

### `core/roster_port.py` (NEW — the boundary)

```python
# Lower layers (passcheck) ask without importing roster. roster registers in ready().
def register_roster_reader(reader) -> None: ...
def roster_for_gameday(team_id: int, gameday_id: int) -> list[dict]: ...   # rows + validation inputs
def active_bans(team_id: int, on_date: date, player_ids=None) -> dict[int, str]: ...
def sideline_for_gameday(team_id: int, gameday_id: int) -> list[dict]: ...
def set_sideline_presence(team_id, gameday_id, entries, actor) -> None: ...
def player_gamedays(player_id: int) -> dict: ...
# raises RosterPortNotRegistered if unwired (fail loud, like core.authz)
```

roster's REST API (`/api/roster/…`) mirrors these for the React app; the port's default adapter
calls roster's services in-process.

---

## 4. Phases

### Phase R1 — Expand: roster app + owned tables + non-destructive data migration

**Files:** create `roster/` (apps.py, models.py, migrations/0001_initial.py,
migrations/0002_copy_from_passcheck.py, management/commands/sync_roster_from_passcheck.py,
admin.py, AGENTS.md); modify `league_manager/settings/base.py` (INSTALLED_APPS),
`.importlinter` (roster sibling of passcheck), `league_manager/urls.py` (mount roster),
`.circleci/scope-mapping.txt`, `scripts/tenancy_matrix.txt`.
**Tests:** `roster/tests/test_models.py`, `roster/tests/test_data_migration.py`.

- [x] Failing test: roster tables exist and mirror the domain (fields/constraints).
- [x] Create the app + models + `0001_initial` (own tables; do NOT touch passcheck).
- [x] Failing test: `0002_copy_from_passcheck` copies Player/Playerlist/PlayerlistGameday/
      PlayerlistTransfer/PlayerHistoryEntry **preserving PKs and FKs**; passcheck tables
      unchanged; idempotent (re-run yields same rows); reverse truncates roster only.
- [x] Implement the copy as a `RunPython` (ORM bulk_create with explicit pks, batched) shared
      with the `sync_roster_from_passcheck` command (truncate-roster + recopy in a transaction).
      Reset MySQL AUTO_INCREMENT past max(pk) (`connection.vendor == "mysql"`); sqlite needs none.
- [x] Wire settings/urls/importlinter/scope/tenancy. `lint-imports` green (roster ∦ passcheck).
- [x] Verify (§5) + commit `feat(roster): own the roster tables with a non-destructive copy`.

**Acceptance:** `migrate` creates roster tables and copies data; passcheck row counts unchanged;
re-running the sync command is idempotent; reverse leaves passcheck intact.

**As built (2026-12-10):** the copy is `roster/legacy_copy.py`, specified by model *name* and
driven by `get_model`, so no `roster -> passcheck` import exists (`lint-imports` proven with a
deliberate bad import). Source tables that do not exist yet are skipped and reported as 0 rows —
passcheck's `PlayerHistoryEntry` is only defined on the unmerged `feat/roster-phase-2`, so on
today's schema the history copy is a no-op. `Playerlist.left_reason`/`season` default (`""`/NULL)
on the same grounds. Verified on the local prod clone: 14 012 players, 5 948 entries, 26 419
participations, 464 transfers copied with identical pks, FKs and `created_at`; AUTO_INCREMENT
left at max+1; reverse emptied roster and left passcheck intact; re-running the command is
idempotent. Also wired: `pyproject.toml` packages (the wheel must ship the app),
`scripts/check_app_boundaries.py` (gamedays may not import roster) and the designer shard.


### Phase R2 — Relocate the implemented management surface into roster

**Files:** move from passcheck → roster (source: the `feat/roster-phase-2` worktree, retired after R2)
the management
views, forms, `history_service`, `roster_season_service`, `season_carryover_service`, the
roster/transfer parts of `roster_authz`, templates, urls, tests. Switch them to `roster.models`.
Split `roster_authz`: roster keeps `roster_read/edit/team_edit`, `transfer_release/accept/league`;
passcheck keeps `passcheck_run_allowed` + `_may_write_roster`. Create `core/roster_port.py` +
roster registration + REST API; point passcheck verification reads at the port.
**Tests:** the relocated tests (adapted to roster models) + `roster/tests/test_relocation.py`,
`passcheck/tests/test_roster_port.py`.

- [x] Failing test: `/roster/team/<id>/list/` renders the season roster from roster tables;
      old `/passcheck/team/<id>/list/` redirects to it.
- [x] Move the management code; repoint imports to `roster.models`; keep the team-rows season
      rule and atomic-write-with-history behaviour. Move tests; keep them green.
- [x] Implement `core/roster_port.py` + roster `ready()` registration + REST endpoints;
      passcheck `PasscheckRosterAPIView`/eligibility read via the port (legacy fallback to its
      frozen tables only if the port is unwired, logged).
- [x] Failing test: passcheck verification returns the same roster via the port as roster's API.
- [x] Remove the relocated management views/urls/templates from passcheck (keep verification).
- [x] Help topic + docs update (`add-help-topic`); verify + commit
      `refactor(roster): relocate roster management out of passcheck behind a core port`.

**Acceptance:** management UI works at `/roster/…` on roster tables; old paths redirect;
passcheck React verification still works, reading roster via the port; passcheck old tables
untouched (frozen).

**As built (2026-12-11).** Complete, including the R3-1 conversion the move forced: the seven
views R2 moved declare their actions (RosterReadGate/RosterEditGate/RosterTransferGate, the
error page as public_read, the two API views through CanPermission("roster.read", legacy=
IsAuthenticated)), and scripts/view_actions_allowlist.txt lost the stale passcheck entries
without gaining any. The rebase onto master's RBAC stack (R3-4/R3-5/R3-7) kept both sides: the
port read/write with its frozen fallback, master's get_passcheck_status, and R3-7's per-side
transfer masking (now in `roster.views.TransferListView`). A gated request costs one constant
`access_leaguerollout` lookup while the area is off; the moved tests pin that.

### Phase R3 — Alpha parity harness + consumer audit

**Files:** create `roster/management/commands/roster_parity_check.py`,
`roster/tests/test_parity.py`; audit doc `docs/topics/features/roster-management/cutover.md`.

- [x] Parity command: compare roster vs passcheck frozen tables row-for-row (players, entries,
      participation, transfers, history) and report diffs; exit non-zero on drift.
- [x] Consumer audit: grep every app for imports of `passcheck.Player/Playerlist/…` and string
      FKs `"passcheck.*"`; list each consumer and its migration target (roster model or port).
      Record in cutover.md. (gamedays/teammanager/league_table/journey/snapshot are candidates.)
- [x] Document the rollback: flip passcheck reads back to its frozen tables; roster writes pause.
- [x] Verify + commit `test(roster): alpha parity harness and consumer audit`.

**As built (2026-12-13).** `roster_parity_check` does two comparisons over the same pks: the
**snapshot** (every frozen row present in roster, column by column; roster-only rows are reported
as expected alpha writes, not drift) and the **read** (per gameday/team, the port's answer against
passcheck's frozen read — jerseys, gameday jersey, selection), with `--gameday/--season/--league/
--all-gamedays` and exit code 1 on drift. `passcheck/tests/test_roster_port.py` pins the harness's
frozen read to `PasscheckService._frozen_roster` and the API row to the port's row. The audit
(`roster/tests/test_consumer_audit.py`, AST-based so it also sees `apps.get_model` and string
references) found and R3 fixed **three real alpha bugs**, all in `access`: the league office's
pass-number admin registered `passcheck.Player` (a fix written to the frozen table verification no
longer reads; the admin URL is now `/league-admin/roster/player/…`), `identity_matching` audited
and unlinked people on the frozen roster, and `seed_roles` proposed a `transfer_approver` from
frozen transfers. Everything else already read roster (home, chat, matchreport, the gamedays
registry hooks, the league export, both demo seeds); journey/progress reads no roster data. The one
allowed reference is the export's `_FROZEN_ROSTER` exclusion map, which must name the frozen models
until Phase C. Ruling: the port stays passcheck's single read path; apps above both layers import
`roster.models` directly, because the port's dict shape is verification's wire contract, not a
general read API (routing a page through it would duplicate every field). Rollback and the
walkthrough are in `docs/topics/features/roster-management/cutover.md`.

**ALPHA GATE (user):** run the full management + verification flow on roster; parity clean;
rollback proven. The user signs off before any contract step. Feature phases 3–10 proceeded during
alpha (Phase 11 extends `passcheck.TeamRelationship` after the contract); the contract (Phase C)
waits for sign-off.

**Signed off 2026-12-13** by the owner (coordination issue #3036, RC-5). Evidence: alpha verified
at tiers 3.1 and 3.3 — static gates 10/10 and #3032 CI green; parity on the stage clone clean
(`--gameday 632` and `--league 4`: 0 missing, 0 roster-only, 0 drifted reads, 14012/14012 Player
rows); UI walkthrough team 23 as staff, carry-over submit + scoped undo. The 3 `left_on` diffs exist
only on the owner's working clone and are accepted as alpha writes. Phase C starts on
`feat/roster-c-contract`.

### Phase 3 — Two-sided transfer workflow (roster, no bans yet)

As rev2 Phase 3, but in `roster` on `roster.PlayerlistTransfer`. `TransferService.initiate/accept/
league_approve/reject`; `select_for_update`; notifications via `NotificationService` (recorded);
delete the old `passcheck/service/repositories/` and `transfer_service.py` once relocated.
History aggregates across roster rows. Tests in `roster/tests/`.
**Acceptance:** sending manager releases → receiving accepts → player moves on roster tables;
liga-admin override; second transfer allowed; stats/history intact.

**As built (2026-12-14):** `TransferService` keeps its constructor and adds the four operations
(plus `handle_transfer` as the old action-name dispatcher). A release is
`team_confirmed_at` + `initiated_by` + `season` on the same `pending` row; `accept` and
`league_approve` complete it and move the player, `reject` records `approved_by` + `note`.
Every decision locks the transfer row (and the source row for a move) with
`select_for_update` and re-checks the status inside the transaction. `NotificationService`
has a single `RecordingBackend` writing `roster.NotificationRecord`; the recipient is the
receiving league's `LeagueSeasonConfig.staff_notification_email` (new field), empty →
`no_recipient`. History entries (`transfer_release_confirmed`, `transfer_accepted`,
`transfer_rejected`, `transferred`) and the notification are written in the same transaction
as the decision. The history page and the player's games list aggregate by `Player`, so a
transfer does not hide the old row's games. `passcheck/service/repositories/` is deleted.

### Phase 4 — On-the-fly Wechselsperren + transparency (roster)

As rev2 Phase 4 in `roster`: `TransferClassifier`, `TransferBanService.quote`, `BanQuery`,
`PlayerBan`, override + note, roster badges + forecast. Config league via
`gamedays.service.season.current_league_ids(new_team)` ∩ transfer season. `LeagueSeasonConfig`
ban fields (league_table migration). Ban data exposed through the core port + REST.
**Acceptance:** ban with rule + forecast on both rosters; override; schedule shift moves the end.

**As built (2026-12-15, branch `feat/roster-phase-4-bans`):** `roster/service/transfer_ban_service.py`
holds `TransferClassifier`, `TransferBanService` (single `quote()` and batched `quotes()` over one
preloaded context, so the query count is flat), `BanQuery` (`bans_for_players`, `active_bans`,
`active_ban_infos`) and the `BanQuote`/`BanInfo` dataclasses. `roster.PlayerBan` (migration 0006)
is created on accept/league override when the quote bans; `LeagueSeasonConfig.transfer_ban_gamedays`
and `_youth` are added in `league_table` 0021. Staff override at `roster/ban/<pk>/override/`
(mandatory end date + note, `roster.edit` at league scope) and lift at `roster/ban/<pk>/lift/`.
The club group and eligibility direction are passcheck's data, registered by passcheck into
`core.roster_port` (roster never imports its sibling); bans are exposed through
`core.roster_port.active_bans` and `/api/roster/team/<team>/bans/`. The roster row badge, the
inbox preview and the transfer-form forecast are the transparency UI.

### Phase 5 — Ban enforcement in passcheck (via the port)

passcheck `get_roster_with_validation` calls `core.roster_port.active_bans(...)`; serializer
returns the ban `validationError` **before** the exemption path; React disables selection.
No roster import in passcheck. Tests: `passcheck/tests/test_ban_enforcement.py` (port mocked /
roster registered), frontend `PlayerModal` test.
**Acceptance:** banned player (incl. youth/female) can't be selected; after end, selectable.

**As built (2026-12-15, branch `feat/roster-phase-5-bans`):** the port row `roster_for_gameday`
carries `player__id` (additive: the REST row serializer does not declare it, so the wire shape is
unchanged and no openapi/ls-client regeneration was needed). `PasscheckService._active_bans` asks
`core.roster_port.active_bans(team_id, gameday.date, player_ids)` once per team (main roster and
each additional team) and hands the map to the serializers as `bans`. `RosterSerializer` owns the
`validationError` field: it returns the ban message or nothing; `RosterValidationSerializer`
checks the ban **first**, then the eligibility validator, so a youth/female exemption cannot skip
it. The row also carries `isBanned`: only a ban locks the selection in `PlayerModal`, while the
other validation errors (max gamedays/subs/strength) keep the existing double-click confirm
(removing an already selected player still works). The write side enforces it too:
`RosterService.set_gameday_selection` refuses submitted ids of banned players with
`core.roster_port.BannedPlayerSelected`, which the passcheck PUT answers as a 400 with the ban
message; unchecking a banned player stays possible. `BanQuery.active_bans` uses the caller's
`player_ids` directly, so the read costs one query less per team. Tests: 11 in
`passcheck/tests/test_ban_enforcement.py` (port mocked, roster-registered real ban, expiry,
unwired port raises, empty roster, exemption proof), the banned PUT and the narrowed-ban query
in `passcheck/tests/api/test_roster_put_gate.py` / `roster/tests/test_transfer_ban.py`, and 3 new
`PlayerModal` vitest cases (ban locked, non-ban override kept, banned selected player removable).

### Phase 6 — Sidelinepässe + presence (roster + passcheck via port/API)

As rev2 Phase 6 in `roster`: `SidelineRole` (+seed), `Playerlist.sideline_role`,
`SidelinePresence`; roster UI tabs; carry-over includes sideline. Presence write goes through
roster's API/port and **inherits the passcheck R0-5 PUT gate** (`passcheck_run_allowed` /
`_may_write_roster` stays in passcheck; roster's presence endpoint is called by passcheck's PUT,
which keeps the gate). passcheck React `SidelinePanel` reads sideline via the port/REST.
**Acceptance:** physio added (no jersey), not counted as player; presence ticked/saved per
gameday; outsider PUT 403; banned sideline can't be ticked.

**As built (2026-12-16, branch `feat/roster-phase-6-sideline`):** `SidelineRole` (seeded in
`roster/0007_sideline_presence.py`) and `SidelinePresence` (unique per playerlist and gameday)
live in roster; `Playerlist.sideline_role` is nullable and a check constraint forbids a jersey
on a sideline entry. The port rows carry `sideline_role`, `sideline_role__name` and
`sideline_present`; `PasscheckService` splits the rows, so the eligibility validator and the
strength count only ever see players, while `SidelineSerializer` serves role, presence and the
ban message. Presence is written by passcheck's PUT via
`roster_port.set_sideline_presence` (inside the same gate and, when the payload carries
`sideline`, the same transaction as the selection), replaced on every PUT and refused for a
ticked banned entry. The roster page shows Spieler:innen/Sideline-Personal tabs; the React
`SidelinePanel` shows the sideline table with the green check-count badge (hidden at zero) and
saves with the roster PUT; the carry-over copies the role. Decisions: a PUT without the `sideline` key leaves presence
untouched (old clients cannot wipe it); rows of another team or without a sideline role are
ignored; the role picker is part of the existing player form (same `roster.edit` permission).

**Review fixes (same branch, 2026-12-16):** the presence read filters `present=True`, so an
unticked entry reopens unticked (B1, with untick/reopen tests at the port and passcheck GET
level); the no-jersey player-form error path has its test (B2); the PUT replaces presence only
for the submitting team, not its related teams; a banned entry is never rendered or resubmitted
as ticked; a transfer keeps the sideline role; and duplicated ids in the payload keep the last
entry instead of hitting the unique constraint.

**Round 7 (2026-12-18):** the tab and passcheck heading are labelled **Sideline-Personal**;
the passcheck heading shows only the green selected-count badge (the "x von y anwesend" info
badge was removed).

### Phase 7 — Manual disciplinary bans (roster)

As rev2 Phase 7 in `roster`; enforcement reaches passcheck via the port (Phase 5 path).
**Acceptance:** staff ban + note blocks passcheck; lift restores; history.

**As built (2026-12-16, branch `feat/roster-phase-7-manual-bans`):** the staff set a
disciplinary `PlayerBan` from a roster or sideline row at
`/roster/player/<row>/ban/[/season/<id>/]` (`PlayerBanCreateView` in `roster/ban_views.py`,
`PlayerBanForm`): start date (default today), required end date, optional rule reference and a
mandatory reason. The row is the entry point and the history target; the ban is on its player.
`ban_type="disciplinary"` and `created_by` are set by the view, and the creation writes the
`ban_set` history entry (the `ban_lifted` one comes from the existing lift). No model change and
no migration: `PlayerBan`, `BanQuery`'s disciplinary branch and the passcheck enforcement
(`core.roster_port.active_bans`) already existed since Phases 4/5. The roster page shows the
"Sperre verhängen" action only to `can_manage_bans` (league-scope `roster.edit`), next to the
existing override/lift actions of an active ban. Tests: `roster/tests/test_manual_ban.py`
(create + history, mandatory note, end before start, today's default, team account 403,
anonymous redirect, 404, RBAC-on league admin, port enforcement, lift restores, roster page
badge + actions).

### Phase 8 — Wechselschluss §60b (roster)

As rev2 Phase 8 in `roster`; `TransferDeadlineService`; `LeagueSeasonConfig.transfer_deadline`;
hardship override + note.
**Acceptance:** past deadline blocks prior-eligible; hardship override allows.

**As built (2026-12-16, branch `feat/roster-phase-8-transfer-deadline`):**
`LeagueSeasonConfig.transfer_deadline` (league_table migration `0022`, editable in the admin and
the league-admin surface through the existing config form) is one date per league and season;
empty means no Wechselschluss. `TransferDeadlineService`
(`roster/service/transfer_deadline_service.py`) resolves the config of the receiving team's
league in the transfer's season (falling back to its current league - the same resolution the
§60a quote uses) and returns a `DeadlineVerdict` (deadline, passed, German reason).
`TransferService.league_approve` refuses a transfer decided after the deadline with
`TransferDeadlinePassed` unless the Liga records a hardship reason; the reason is stored in the
already-existing `PlayerlistTransfer.hardship_note` and the transfer completes normally. The
decision form shows the deadline (info before, danger after), asks for the hardship field only
once it has passed and requires it for an approval; `handle_transfer` passes it through. The
deadline day itself still allows a transfer. Tests: `roster/tests/test_transfer_deadline.py`
(lookup incl. season-less and current-league fallback, block, hardship override, deadline day,
form field shown/hidden/required, hardship passed to the approval).

### Phase 9 — Pass-number approval (roster)

As rev2 Phase 9 in `roster`; `PassNumberChangeRequest`; team request vs privileged direct edit;
inbox + notification + history.
**Acceptance:** request pending → approval changes number; direct edit bypasses.

**As built (2026-12-17, branch `feat/roster-phase-9-pass-number`):**
`PassNumberChangeRequest` (roster migration) keeps the requested number, the reason, the status
and both actors of a decision. `PassNumberService` (`roster/service/pass_number_service.py`) runs
the two paths in `select_for_update` transactions: a team *requests* (mandatory reason, one
pending request per player - a conditional unique index would be ignored on MariaDB - and no
request for the number the player already has), the league *approves* (writes
`Player.pass_number`, the pass belongs to the player, not to one roster row) or rejects; a
Liga-Admin edits the number *directly*, which creates no request at all. The player page's
pass-number button opens `/roster/player/<row>/pass-number/`: `roster.edit` on the team gives the
request form, league-scope `roster.edit` the direct edit. The league inbox
`/roster/pass-number/list/` lists the requests with status tabs, the decision page
`/roster/pass-number/<pk>/decide/` approves or rejects. A request records a
`NotificationRecord` to the league's `staff_notification_email` (no SMTP) and the history:
`pass_number_requested`, `pass_number_approved`, `pass_number_rejected`; the direct edit is an
`updated` entry with the old and new number. Tests: `roster/tests/test_pass_number.py`
(request waits, approval changes, rejection keeps, second pending refused, unchanged number
refused on both paths, decided twice, direct edit bypasses, no-recipient notification, team
request page, incomplete form, staff direct edit, outsider 403, team account cannot decide,
inbox tabs and flat team lookup, decision page approves, second decision reports the error,
decision without a choice).

### Phase 10 — Import pipeline (roster, interface only)

As rev2 Phase 10 in `roster`; adapter protocol + preview/confirm + stub.
**Acceptance:** fake adapter preview/apply with history; production stub message.

### Phase 11 — Spielberichtsbogen markers A / 2 / J (roster + passcheck, #3035)

Implements [#3035](https://github.com/dachrisch/leaguesphere/issues/3035) against the BSO Flag
Football 2026 (§16, §55, §68, §69, §98): the Spielberichtsbogen's "A" column is filled per player
from data instead of by hand. See decision 25.

**Files:** modify `roster/models.py` + migration, `roster/forms.py`, `roster/views.py`,
`roster/templates/roster/` (player edit/roster row), `roster/api/serializers.py`,
`roster/admin.py`; `passcheck/models.py` + migration, `passcheck/admin.py` (`TeamRelationship`
lower teams); `access/league_admin.py` (`PlayerAdmin` fields for the two markers,
`TeamRelationshipAdmin` `lower_teams` field + queryset + guard); `matchreport/service/report_data.py`,
`matchreport/templates/matchreport/_players.html`, `matchreport/templates/matchreport/print/_game_sheet.html`;
roster overview/help docs and this plan; `scripts/tenancy_matrix.txt` if a new table is used.
The `roster/admin.py` and `passcheck/admin.py` registrations are the is_staff `/admin/` surfaces;
the real `LEAGUE_ADMIN` maintenance surface is `access/league_admin.py` (preset `LEAGUE_ADMIN`
in `access/actions.py`). Migrations are renumbered on rebase after Phase 6/7 if needed, and
`makemigrations --check` must stay clean.
**Tests:** `roster/tests/test_player_markers.py`,
`passcheck/tests/test_team_relationship_lower_teams.py`, `matchreport/tests/test_report_data.py`
(markers, borrowed lower-team player, fixed query count), `access` league-admin tests for the
Player fields and `lower_teams` guard, sheet view/print tests and query assertions flat with
roster size and games.

- [ ] Failing test: `roster.Player.foreigner_marker` and `has_youth_pass` default False, are
      editable through the player form only at league scope (`roster.edit` / staff or
      `LEAGUE_ADMIN`; team manager reads them read-only), and changes enter the player history.
- [ ] Implement the Player fields + form/authz + history + roster API/serializer fields and
      migrations; expose the fields in `access/league_admin.PlayerAdmin` (LEAGUE_ADMIN surface)
      and the staff admin.
- [ ] Failing test: `passcheck.TeamRelationship.lower_teams` marks lower partner teams; members
      are limited to the row's direct `additional_teams` (same Verein) and do not affect other
      clubs; `lower_teams` does not change `club_groups` / §59 classification; the
      `access/league_admin.TeamRelationshipAdmin` queryset/guard only allows configurable
      leagues and same-Verein direct partners.
- [ ] Implement `lower_teams` + migration + `access/league_admin.py` `TeamRelationshipAdmin`
      field/queryset/guard tests; roster never imports passcheck.
- [ ] Failing test — `matchreport` `PlayerRow.markers`: A when `foreigner_marker`, J when
      `has_youth_pass` (never derived from birth year), 2 only for a borrowed row whose lender
      team id (carried through the borrowed-row move, not matched on the `lent_from` display
      label) is in the displayed team's `lower_teams`; the existing `_move_borrowed_players`
      skip when the lender also plays is intended (that lender keeps its own team and no "2" row
      is produced); markers concatenate in fixed order A, J, 2 (e.g. "AJ2", "J"; blank when
      none); no marker is loaded when `rosters=False` / the reader lacks `passcheck.read`.
- [ ] Implement `PlayerRow.markers` in `report_data.py` (same fixed query count; one
      relationship read) and render it in the screen `_players.html` and print `_game_sheet.html`
      A column; keep HTML escaping (no `|safe`).
- [ ] Later check (follow-up, not blocking): §55 at most two "2" players per game, with women
      and male players up to 19 exempt from the "2" limit. The §69 "A" limit is now enforced
      in passcheck through `LeagueSeasonConfig.max_foreigner_marker_players` (default 3,
      configurable); Phase 11 also stores the markers and fills the column.

**Acceptance:** a player with `foreigner_marker` prints A, one with `has_youth_pass` prints J
(independent of birth year), a player borrowed from a marked lower team of the same club prints
2, an unmarked or peer-club player prints blank; screen and print show the same markers (masked
when the reader lacks `passcheck.read`); no manual entry is needed in the "A" column.

**Round 7 (2026-12-18):** on screen the first column is `#`, the sideline block is labelled
**Sideline-Personal** in a roster-styled table with a selected-count badge, and team headings
carry the player-count badge; print has no count badges.

**Round 8 (2026-12-18):** screen and print both use `#` as the first column and
**Sideline-Personal** as the sideline heading. The sideline table sits directly below the
Kader table with a small margin; on screen the Passcheck/Notiz row follows below both tables
and the submit confirmation shows **Anzahl Sideline-Personal** below **Anzahl Spielende**; on
print the Sideline-Personal table always ends with two empty rows.

**Round 9 (2026-12-18):** the printed A-column legend uses the smaller `.legend`
(9px) style and reads `A: A = Ausländer, J = Jugendpass, 2 = unteres Team` (A, J, 2
order).

### Phase C — Contract: drop passcheck's old roster tables (AFTER alpha sign-off)

**Precondition:** user alpha sign-off; parity clean; every consumer from the R3 audit migrated
to roster models or the port; passcheck verification fully on the port (no frozen-table reads).

**Decision (owner, 2026-12-13):** the `?season=` query-parameter fallback is **removed completely**
in this phase — no redirect and no compatibility shim. It was the first version of the
season-scoped URL and nobody uses it.

- [x] Failing test: no app imports `passcheck.Player/Playerlist/PlayerlistGameday/
      PlayerlistTransfer/PlayerHistoryEntry` (audit grep empty); passcheck verification uses the port.
- [x] Migrate remaining consumers (string FKs `"passcheck.*"` → `"roster.*"`; imports → roster
      or port). Re-run parity + full suite.
- [x] Make `0002_copy_from_passcheck` self-contained (its own copy loop) **before** deleting
      `roster/legacy_copy.py`: the migration imports it, so deleting the module breaks a fresh
      database and CI.
- [x] Migration removing passcheck's old roster models (state) + dropping their tables
      (database). Keep `PasscheckVerification`/`EligibilityRule`/`TeamRelationship`. Order:
      `RemoveField(Playerlist, "gamedays")` **before** `DeleteModel(PlayerlistGameday)` (the M2M
      names it as its through model), then the other `DeleteModel`s; the migration must
      `depend on ("roster", "0002_copy_from_passcheck")` so a fresh install copies before the
      source tables go.
- [x] Remove URL continuity outright: the 14 `/passcheck/…` 302 redirects **and** the `?season=`
      fallback in `roster/views.py` (the path segment is the only form from then on).
- [x] Remove frozen counterparts / legacy fallbacks; update tenancy matrix, scope mapping, docs.
      Inventory the RC-4 audit added: the 5 dead passcheck roster templates
      (`templates/passcheck/{roster_list,player_gamedays_list,playerlist_transfer_list}.html`,
      `templates/passcheck/forms/playerlist{,_transfer}_form.html`), the roster URL in
      `league_manager/templates/llms.txt` + `llms-full.txt` (`/passcheck/team/{id}/list/` →
      `/roster/team/{id}/list/`), `Allow: /roster/team/` in `robots.txt`, the R3 frozen decoys in
      `access/tests/test_league_admin.py` and `roster/tests/test_player_leave.py` (`?season=`
      cases), and keeping the boundary half of `passcheck/tests/test_roster_port.py` (only the
      frozen pin and fallback tests go).
- [x] Verify + commit `refactor(passcheck)!: drop the legacy roster tables after roster cutover`.

**As built (2026-12-13).** Complete. `passcheck/migrations/0011_drop_frozen_roster.py` does the
drop in the required order and depends on roster's `0002`, which now carries its own frozen copy
loop (`legacy_copy.py` and `sync_roster_from_passcheck` deleted). The R3 consumer audit became
`roster/tests/test_contract.py`: the four models must not resolve (`LookupError`) and no module
outside `roster/` may import or name them, with an empty allowlist. The 14 redirect routes and the
`?season=` read are gone; the season is a path segment only. Frozen decoys and fallback tests
removed; the fail-loud port contract kept. Also cleaned up: the 5 dead templates, the `/llms.txt`
and `/llms-full.txt` roster URLs, `robots.txt`'s `/roster/team/` allowance, the tenancy matrix rows
and the regenerated i18n inventory. Rulings: `access/service/identity_matching.py` keeps its
`apps.get_model("roster", …)` style (it is the module's pattern and names the real app now); the
`test_contract.py` guard replaces the deleted `test_consumer_audit.py` rather than disappearing
with it. Verified: 1736 passed / 1 skipped, branch gate 116 functions / 0 missing, query assertions
206/206, a fresh database replays every migration (`--create-db`, no `--nomigrations`), scope, i18n,
boundaries, tenancy, view actions, events, size, complexity, black and `lint-imports` green.

**RC-5 (open, coordination issue #3036):** (a) inline copy loop — forced by the migration import;
(b) accept the 3 `left_on` diffs as alpha writes; (d) delete `sync_roster_from_passcheck`. The R3
agent and the RC-4 audit recommend all three; the owner's RC-5 answer closes the item.

**Migration note:** `roster/migrations/0002_copy_from_passcheck.py` calls `roster/legacy_copy.py`.
Deleting the copier breaks a fresh database / CI, so the migration is squashed or gets its own
frozen copy of the copy loop before `legacy_copy.py`, its command and the parity harness go.

**Run order:** on a prod-clone stage, and **before** the destructive migrate: run
`sync_roster_from_passcheck` then `roster_parity_check` (that is the last rollback snapshot), and
record the `left_on` decision in this plan — both the command and the harness are deleted by the
same phase. Then the destructive migration on that clone, smoke-test verification + management,
then production.


**Acceptance:** passcheck no longer owns roster tables; all roster data lives in roster;
verification + management work end-to-end; full suite green.

---

## 5. Verification gates per phase

```bash
pytest roster passcheck league_table gamedays -v
black .
python3 scripts/check_scope_coverage.py
python3 scripts/check_app_boundaries.py --root .
pip install import-linter==2.17 && lint-imports        # roster ∦ passcheck; both → core/gamedays
python3 scripts/check_branch_coverage.py --coverage coverage.json --base origin/master --shard <shard>
python3 scripts/check_query_assertions.py --base origin/master
python3 scripts/check_source_size_budget.py --base origin/master   # new files <=900
pip install radon==6.0.1 && python3 scripts/check_complexity_budget.py --base origin/master
python3 scripts/check_frontend_boundaries.py --base origin/master
python3 scripts/check_event_literals.py
uv run python scripts/check_openapi_schema.py            # roster REST added to the contract
python3 scripts/check_generated_types.py                 # regenerate ls-client types --update
cd passcheck && npm run verify
```

Data-migration tests must assert PK/FK preservation, idempotency, passcheck-unchanged, and
reverse-safety. Staging verification each phase; no manual prod edits. The contract migration
is destructive — run only after alpha sign-off, on a prod-clone stage first.

---

## 6. Review focus

1. **PK/FK preservation in the copy** — history/participation must line up; AUTO_INCREMENT reset
   on MySQL so new roster writes don't collide with copied pks.
2. **Idempotent + reversible migration** — re-run safe; reverse truncates roster only, never
   passcheck.
3. **Frozen passcheck tables** — no writes during alpha; parity harness catches drift.
4. **Port wiring** — `RosterPortNotRegistered` fails loud; passcheck never imports roster.
5. **Consumer audit completeness** — every `passcheck.*` roster consumer migrated before contract.
6. **PUT gate inheritance** — sideline presence keeps the R0-5 gate.
7. **Concurrent transfer decisions** — `select_for_update` + status re-check.
8. **Missing config / legacy NULL-season rows / crafted POSTs / jersey collisions** — as rev2.
9. **Sheet markers A / 2 / J (§16/§55/§68/§98, #3035)** — pass-level flags only (never derived
   from birth year), "2" only from the explicit same-Verein lower-team designation
   (`lower_teams ⊆ additional_teams`, never an input to `club_groups`), blank when none, role
   masking and flat query counts hold, LEAGUE_ADMIN surface covered, and counts are not hard
   limits here.

---

## 7. Delivery workflow

Per roadmap §5: one `gh stack` layer per phase; signed conventional commits; PRs ready for
review; CI green incl. gates; staging verification; agent never merges. **Phase C is gated on
explicit user alpha sign-off.** Coordinate with the RBAC stack: roster owns the feature files;
passcheck verification wiring stays minimal so RBAC R3/R5 and this stack rarely share a file
(shared files: `.importlinter`, settings, root urls, scope-mapping, tenancy matrix — small,
append-only edits).

---

## 8. Out of scope

§57; automatic §16/§55 derivation (the youth-pass flag and lower-team designation are explicit
Phase 11 data, not derived from birth year or league order); the §69/§55 count limits (later
check); real SMTP; concrete import connector; sideline transfer workflow; re-implementing RBAC
R3/R5; season date ranges. Dropping passcheck tables before alpha sign-off is forbidden.

---

## 9. Requirement traceability

| Requirement | Phase |
|---|---|
| roster owns the tables (hard path) | R1 |
| Non-destructive migration, keep passcheck tables | R1 |
| Alpha verification then delete | R3 + alpha gate + C (done 2026-12-13) |
| Relocate implemented phases 1–2 | R2 |
| passcheck↔roster exchange via API/port | R2 (port+REST), 5/6 |
| Season roster + carry-over | R2 (relocated) |
| Soft delete + reasons + history | R2 (relocated) |
| Two-sided transfers (D26) | 3 |
| On-the-fly bans + override + forecast | 4 |
| Ban enforcement in passcheck | 5 |
| Sidelinepässe + presence | 6 |
| Manual bans | 7 |
| Wechselschluss | 8 |
| Pass-number approval | 9 |
| Import interface | 10 |
| Spielberichtsbogen markers A / 2 / J (#3035) | 11 |
| RBAC authz port (off) | R2 + all |
| URL continuity (redirects) | R2 (removed in C) |
| Drop legacy tables after sign-off | C (done 2026-12-13) |
