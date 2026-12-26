# roster/ — AGENTS.md

> Module guide. For repo-wide commands, testing setup, and deployment policy see the
> [root AGENTS.md](../AGENTS.md).

## Purpose

The **roster domain**: players, roster entries per team and season, gameday participation,
transfers, and the player's history. It owns the roster tables and the whole management UI under
`/roster/…`.

## Role in the system

`roster` is a **sibling of `passcheck`** in `.importlinter` (`passcheck | roster | officials`).
Neither imports the other; both import `gamedays`, `league_table` and `core` downward.

- **passcheck** keeps verification: `PasscheckVerification`, `EligibilityRule`,
  `TeamRelationship`, the eligibility engine and the on-site React app. It reads roster data
  through `core/roster_port.py` (registered by roster in `AppConfig.ready()`), never by import.
- **roster** exposes the same objects over its REST API (`/api/roster/…`) for the React app and
  for object exchange.

### Cutover state (read this before touching the models)

rev3 delivered via **expand → migrate → alpha → contract**, and it is complete:

| Phase | What it did | State |
| --- | --- | --- |
| R1 | `roster` app + owned tables + non-destructive PK-preserving copy from passcheck | done |
| R2 | management views/forms/templates move here; `core.roster_port.py` + REST API | done |
| R3 | alpha parity harness + consumer audit | done |
| alpha gate | human sign-off on the full flow | signed off 2026-12-13 |
| C | drop passcheck's old roster tables | done 2026-12-13 |

**Phase C deleted passcheck's frozen roster tables**, the copy machinery
(`legacy_copy.py`, `sync_roster_from_passcheck`) and the parity harness. There is no second copy
and no rollback any more: `roster_*` is the only home of roster data. `tests/test_contract.py`
keeps it that way (the former models must not resolve, and no production module may name them).

## Key files

- `models.py` — `Player`, `Playerlist`, `PlayerlistGameday`, `PlayerlistTransfer`,
  `PlayerBan`, `NotificationRecord`, `PlayerHistoryEntry`, `SidelineRole`,
  `SidelinePresence`. Tables are `roster_*`; constraint
  names carry the `roster_` prefix
  because SQLite keeps index names per database, not per table.
- `migrations/0001_initial.py` — creates the tables. `0002_copy_from_passcheck.py` — the original
  copy out of passcheck; since Phase C it carries its own frozen copy loop (a migration never
  imports evolving app code) and is a no-op on a fresh database.
- `urls.py` — mounts `/roster/…`. A player action scoped to a season carries it as a path
  segment (`/roster/player/<id>/leave/season/<season>/`), and that segment is the **only** form:
  Phase C removed the `?season=` fallback. The bare route stays for a row without a season.
  The legacy roster list routes (`/roster/team/<pk>/list/…`) permanently redirect to the public
  team dashboard in `teammanager` (`/club/<slug>/team/<pk>/list/season/<season>/`, #3370).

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
  exists (trade the player back). The roster page annotates rows with `has_approved_transfer`
  and hides the **Reaktivieren** button for them (players and sideline). A team-change leave
  *without* a transfer can still be reactivated and keeps the button.
- **Transfers are two-sided (D26; completion Liga-only since the owner decision
  2026-12-16)**: the sending team releases (`TransferService.initiate`, Landesverband
  confirmation required), the receiving team may reject (`reject`), and only a Liga-Admin
  approves (`league_approve`) or rejects at league scope. The player moves only on the Liga
  approval: the giving row closes and a receiving row opens in one `select_for_update`
  transaction that re-checks `status="pending"`, so a stale second decision cannot move the
  player twice. Notifications go through `NotificationService`, whose only
  backend records a `NotificationRecord` (no SMTP); the recipient is the receiving league's
  `LeagueSeasonConfig.staff_notification_email` for the transfer season, and an empty address
  records `status="no_recipient"` instead of dropping it. The player's games list and history
  aggregate across rows by `Player`.
- **Spielgemeinschaften (SG, #3243) are teams co-owned by 2–5 clubs, never a merged
  Verein.** An SG team has `is_sg=True`, no `Team.club`, and `sg_clubs` member clubs;
  it has its own name and optional own logo with no fallback to a member club's logo.
  Membership changes go through `set_sg_clubs` (validates the 2–5 range and audits
  each club through `ClubHistoryService.record`); direct `sg_clubs` M2M writes are not
  supported and bypass validation/audit. Club groups ignore SG membership: a transfer
  between two member clubs of an SG is still a transfer with the §59/§60a ban. A
  player's home club is the club of their active non-SG roster entry: a move from a
  member-club team into its SG, or from the SG back to that home club, is a loan
  (**not a transfer, no ban**). A move from the SG to a different member club, or to
  any other club, is a transfer with the ban. Per league,
  `TeamRelationship(team=SG, additional_teams=<member clubs' teams>)` wires
  the existing borrowing flow in passcheck (`additionalTeams`/gameday selection) and
  matchreport (`lent_from`, `lower_teams` → "2" marker); member club managers reach the
  SG team for roster/role/referee actions through their club-scoped `CLUB_MANAGER`
  grant, and the club page marks the SG and lists its member clubs.
- **Wechselsperren (`§60a`) are computed, not stored.** `TransferClassifier` decides whether a
  move is a transfer at all (`§59`: same Verein + upward `EligibilityRule` = no transfer);
  `TransferBanService.quote` counts the receiving team's next N Spieltage after the transfer's
  `created_at` (config `LeagueSeasonConfig.transfer_ban_gamedays[_youth]`, youth = 19 and
  younger (RC-9(a), owner decision 2026-12-16), floored at 3 for adult males), so a
  rescheduled gameday moves the end with no data change. Approval creates a `PlayerBan` link
  row whose `end_date` is the staff override (mandatory note) and whose `lifted_at` ends it;
  `BanQuery` resolves the effective end. The roster page shows the
  badge on the row, the transfer list and form show the forecast. The club group and the
  eligibility direction are passcheck's data, read through `core.roster_port` (passcheck
  registers the club reader in `ready()`); bans reach passcheck through
  `core.roster_port.active_bans` and `/api/roster/team/<team>/bans/`.
- **Manual bans (Phase 7) are the staff-set kind.** A Liga-Admin (`roster.edit` at league scope)
  sets a disciplinary `PlayerBan` from a roster or sideline row: `PlayerBanCreateView` writes the
  row's player with a period, an optional rule reference and a mandatory reason, then the
  `ban_set` history entry. It shares the lift (`ban_lifted`), the override and the passcheck
  enforcement of the §60a bans - nothing is computed for it, the row itself is the ban.
- **The Wechselschluss (§60b) is the season's transfer deadline.** `LeagueSeasonConfig.transfer_deadline`
  (in `league_table`) is the last day a transfer can be completed; `TransferDeadlineService`
  resolves it through the receiving team's league in the transfer's season (its current league
  as fallback) and `TransferService.league_approve` raises `TransferDeadlinePassed` after it
  unless the Liga records a hardship reason, stored in `PlayerlistTransfer.hardship_note`. The
  decision form shows the date and only asks for the reason once it has passed.
- **Pass numbers change only through the pass-number workflow.** `Player.pass_number` belongs
  to the player. A team requests a change from the roster's pass-number button
  (`PassNumberChangeRequest`, one pending request per player, mandatory reason); the league
  inbox `/roster/player-change-request/list/` decides, and only an approval writes the number. A
  Liga-Admin edits directly instead (no request). A request records a notification for the
  league and the history (`pass_number_requested/approved/rejected`); a direct edit is an
  `updated` entry with the old and new number. The same request model also carries jersey
  number and marker changes from the player edit form (`jersey_number_requested/approved/rejected`,
  `markers_requested/approved/rejected`, optional `requested_jersey_number`,
  `requested_foreigner_marker`/`requested_has_youth_pass`); a request stores its
  `playerlist` row, the roster list renders A/J columns and a pending-change badge on a player
  with an open request, and the decision page shows one row per change with the old and the
  requested value. The inbox status tabs are path URLs (`/roster/player-change-request/list/status/<status>/`),
  show the deciding user (masked anonymously), and decisions record a
  `pass_number_decided`/`jersey_number_decided`/`markers_decided` notification for the team
  account.
- **Import interface (Phase 10).** `service/import_service.py` defines `RosterImportAdapter`
  (`fetch_rows(team, season) -> list[ImportRow]`), `ImportPreview` and `RosterImportService`:
  preview dedupes by pass number and marks existing `Player.pass_number` rows; apply runs one
  transaction, skips existing pass numbers, rejects sideline rows with a jersey or an unknown
  role, reports active jersey collisions, creates `Person`/`Player`/`Playerlist` and writes
  `imported` history. `get_import_adapter()` returns `None` in production until a source is
  chosen; `import_views.RosterImportView` catches `ImportNotConfigured` and shows the friendly
  "Import noch nicht verfügbar" stub. The roster page links it behind `roster.edit`.
- **Spielberichtsbogen markers A / 2 / J (Phase 11, #3035).** `Player.foreigner_marker`
  (A, §68/§98; §68 No. 3/4 exceptions = unflagged) and `Player.has_youth_pass` (J, §16/§98,
  never derived from birth year) are pass-level flags. `passcheck.TeamRelationship.lower_teams`
  is a subset of the row's direct `additional_teams` and never feeds `club_groups`/§59; the
  LEAGUE_ADMIN surfaces are `access.league_admin.PlayerAdmin` and `TeamRelationshipAdmin` (guard
  enforces the subset). `PlayerlistCreateForm` lets a team manager set both flags while
  creating a player; `PlayerlistUpdateForm` lets a team manager request pass-number, jersey
  number and marker changes (one pending `PassNumberChangeRequest`), while a league-scope
  `roster.edit` edits directly; changes land in the history. `matchreport` fills the game sheet's A column on screen and print from the
  borrowed-player lender team id and `lower_teams`: A if `foreigner_marker`, J if
  `has_youth_pass`, 2 only when the lender is marked lower (order A, J, 2; blank when none).
  Passcheck exposes both flags as A/J badges on roster rows and the player popup;
  `LeagueSeasonConfig.max_foreigner_marker_players` (default 3, configurable) is sent as
  `max_foreigner_marker_players` on the passcheck team validator, and the frontend
  `MaximumForeignerMarkerPlayersValidator` hard-blocks every unselected A player once the
  selected A count reaches the limit. It overrides `showMessage()` to false so the passcheck
  shows only the per-player error hints from this rule (other validator messages still show).
  The §55 "2" limit is still a later check. The matchreport game sheet renders the checked
  sideline presences per team on screen and print under **Sideline-Personal**, directly below
  the Kader table with a small margin (screen: roster-styled table, selected-count badge
  behind the heading, Passcheck/Notiz row below both tables; print: two empty rows always at
  the end). Both use `#` as the first column; screen team headings carry a player-count badge
  while print has no count badges. The roster page labels the sideline tab and summary
  **Sideline-Personal**.
- **Sideline entries are not players.** A `Playerlist` row with `sideline_role` (seeded
  `SidelineRole`: Trainer, Physio, Teamarzt, Betreuer, Cheerleader, Social-Media,
  Sonstiges) has no jersey (a check constraint enforces it), is split from the player list in
  `RosterService.get_roster` and `PasscheckService.get_roster_with_validation`, and never
  reaches the eligibility validator or the strength count. Its gameday presence is
  `SidelinePresence` (unique per entry and gameday), written only by passcheck's roster PUT
  through `core.roster_port.set_sideline_presence` (so the R0-5 gate holds) and replaced on
  every PUT that carries a `sideline` key, scoped to the submitting team. A ban covers it:
  `RosterService.set_sideline_presence` refuses a ticked banned entry with `BannedPlayerSelected`,
  and a banned entry is never rendered or resubmitted as ticked. The carry-over copies the role,
  and a transfer keeps it.


## Conventions & gotchas

- `PlayerlistCreateForm._jersey_is_taken` refuses a number another active row of the team has in
  the same season: MariaDB does not create the model's conditional unique constraint (W036).
- **Never** import `passcheck` here and never import `roster` from passcheck; `lint-imports`
  blocks it. Use the core port or the REST API.
- `Playerlist.season` stays nullable forever: rows that predate the season cannot be guessed.
  The team-rows season rule (moved here in R2) is the resolver.
- Every DB-touching test asserts a query count (`assertNumQueries`); the changed-test gate is
  enforced by `scripts/check_query_assertions.py`.
- New models need a row in `scripts/tenancy_matrix.txt` or `check_tenancy_coverage.py` fails.
- A migration must not import application code (it replays forever): the copy loop lives in
  `0002`, not in a module.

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

## i18n

- This app's backend catalog (`locale/<language>/LC_MESSAGES/django.po`) lands with its
  i18n PR; until then the German source text is the fallback. German stays the source
  language and English is filled alongside.
- Update catalogs with `python3 scripts/update_i18n_catalogs.py --app <app>`, never with
  `makemessages` by hand. Conventions:
  [ADR 0033](../docs/topics/architecture/adr/0033-i18n-catalog-keys.md).
