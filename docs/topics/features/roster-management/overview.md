# Roster management

> **Status:** complete through the contract (Phase C) of the rev3 plan
> ([roster management plan](../../planning/current/2026-12-01-roster-management-plan.md)).
> The alpha gate was signed off on 2026-12-13 and Phase C dropped passcheck's frozen tables the
> same day. The feature phases 3–11 continue on top of this cutover.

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
| Journey analytics (read-only) | `journey` / `journey_dashboard` | `/journeys/dashboard/`, `/api/journey/roster-management-stats/` |

`roster` is a **sibling of `passcheck`** in `.importlinter`: neither imports the other. They
exchange objects two ways:

- **`core.roster_port`** — passcheck asks for roster rows in process (`roster_for_gameday`,
  `player_gamedays`, `set_gameday_selection`, `active_bans`). `RosterConfig.ready()` registers
  the reader; an unwired port raises `RosterPortNotRegistered` instead of serving an empty
  roster. The reverse direction (club group and eligibility direction for the transfer
  classifier) is registered by passcheck, so roster never imports its sibling either.
- **REST** — `/api/roster/team/<team>/gameday/<gameday>/`,
  `/api/roster/player/<id>/gamedays/` and `/api/roster/team/<team>/bans/` for the React app and
  anything else speaking HTTP.

## Tables

`roster` owns `Player`, `Playerlist`, `PlayerlistGameday`, `PlayerlistTransfer`,
`PlayerBan`, `PlayerHistoryEntry` and `NotificationRecord`. That is the **only** home of roster data:
passcheck's copies of the same names were frozen during the alpha and dropped in Phase C,
together with the copy command and the parity harness.

Two practical consequences of the split, worth knowing before touching a consumer:

- Reverse accessors on the shared models are `roster_*` (`team.roster_entries`,
  `gameday.roster_participations`, `person.roster_players`) so they cannot collide with any
  future passcheck default.
- Everything that *shows* roster data reads `roster`: the home page's roster card, the chat
  copilot's team view, the match report's player list, the gameday data hooks
  (`gamedays.service.roster_hooks`), the league export (`access.service.export_league`) and the
  league office's pass-number fix (`access/league_admin.py`). The audit history is in
  [cutover.md](./cutover.md); `roster/tests/test_contract.py` keeps the dropped models dropped.

## Behaviour kept from the feature work

- **Season scoping** with the team-rows rule (`roster.service.roster_season_service`): the
  current season is the newest season the team itself appears in — never a league-level guess.
  Legacy rows with a NULL season still resolve by `joined_on` year.
- **Soft delete**: leaving sets `left_on`/`left_reason`; the row stays in the roster, history and
  exports, and can be reactivated. A row with an approved transfer (the player changed teams) is
  refused by the reactivate action and its **Reaktivieren** button is hidden on the roster page
  (trade the player back instead); a legacy team-change leave without a transfer can still be
  reactivated.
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
- **URL continuity is over**: the old `/passcheck/team|player/…` management paths served 302
  redirects during the alpha; Phase C removed them (404) together with the `?season=` fallback.
  The season is a path segment (`/roster/player/<id>/leave/season/<n>/`) and nothing else.
- **Two-sided transfers (Phase 3, D26; completion Liga-only since the owner decision
  2026-12-16)**: the sending team releases (confirming the Landesverband was informed), the
  receiving team may reject, and only a Liga-Admin approves (`league_approve`) or rejects at
  league scope; the approval closes the giving row (`left_reason=team_change`) and opens the
  receiving one, in one `select_for_update` transaction. Notifications are *recorded*
  (`NotificationRecord`) rather than emailed - email stays an interface. The player's games
  list and history aggregate across both rows by `Player`.
- **Wechselsperren (Phase 4, §60a) are quoted on the fly**: the classifier skips same-Verein
  upward moves (§59), the quote counts the receiving team's next N Spieltage after the
  transfer's `created_at` (config per league/season, floor 3 for adult males, optional youth
  value for players aged 19 or younger - RC-9(a), owner decision 2026-12-16), and a schedule
  change moves the end without touching data. Completion creates a `PlayerBan` link row;
  staff can override the end with a mandatory note or lift the ban, both visible in the
  quote, the roster badge, the inbox and the history.
- **Manual bans (Phase 7) are staff-set, not computed**: a Liga-Admin with `roster.edit` at
  league scope sets a disciplinary `PlayerBan` on a roster or sideline row (period, optional
  rule reference, mandatory reason). The row is the entry point, the ban is on the player; it
  gets a `ban_set` history entry, and the lift adds `ban_lifted`. Override, lift and the
  passcheck enforcement are the same ones the §60a bans use.
- **The ban is enforced in the passcheck (Phase 5)**: verification asks
  `core.roster_port.active_bans` for the gameday date and the roster's players, and a banned
  player carries the ban message as `validationError` *before* the eligibility validator (so a
  youth/female exemption does not skip it). The player cannot be selected in the React passcheck
  until the ban ends.
- **Sidelinepässe with gameday presence (Phase 6)**: a `Playerlist` row with a `sideline_role`
  (Trainer, Physio, Teamarzt, Betreuer, Cheerleader, Social-Media, Sonstiges) is a
  sideline entry: no jersey, never counted as a player or in the strength, never run through the
  eligibility validator, and split from the players in the roster page tabs and the passcheck.
  Presence is `SidelinePresence` per gameday, selected in passcheck's **Sideline-Personal**
  table below the relation teams (role instead of jersey, pass number shown): clicking a row
  opens the same detail popup flow as a player (select/deselect or skip with the arrows, saved
  on every roster PUT, which inherits the passcheck R0-5 gate). Selecting a person waits
  briefly and jumps to the next entry, closing after the last; the heading carries only the
  player-list green check badge with the selected count, hidden while nobody is selected (the
  old "x von y anwesend" info badge is gone); the submit confirmation overview shows
  **Anzahl Sideline-Personal** with the selected count right below **Anzahl Spielende**. A ban
  covers the sideline too: a banned entry cannot be selected. Checked sideline entries are shown
  on the matchreport game sheet screen under the **Sideline-Personal** heading directly below
  the Kader table with a small margin (roster-styled table with selected-count badge, name,
  pass number, role and first column `#`), with the Passcheck/Notiz row below both tables; in
  print they appear below the Kader table with a small margin under **Sideline-Personal**
  (`#`, name, pass number, role; unchecked entries omitted) and always have two empty rows at
  the end for manual additions. All player and sideline tables use `#` as the first column; on
  screen the team heading carries a player-count badge, while the print sheet has no count
  badges. The carry-over copies sideline entries with their role.
- **Wechselschluss (Phase 8, §60b)**: `LeagueSeasonConfig.transfer_deadline` is the last day a
  transfer can be completed in a season (empty = no deadline). `TransferDeadlineService` reads it
  for the receiving team's league in the transfer's season; past it, the Liga approval is refused
  (`TransferDeadlinePassed`) unless the Liga records a hardship reason, stored in
  `PlayerlistTransfer.hardship_note`. The decision form shows the date and asks for the reason
  only once the deadline has passed. Transfers land in the source team's current season (or
  the receiving team's newer season if it already has one), so a legacy row does not
  disappear into an old season; the transfer list's status tabs are path URLs
  (`/roster/transfer/list/status/<status>/`) and show the approving/rejecting user (masked
  for anonymous visitors).
- **Pass-number changes (Phase 9)**: the pass number belongs to the player. A team asks for a
  new one from the roster's pass-number button (mandatory reason, one pending request per
  player); the league decides in the inbox (`/roster/player-change-request/list/`), and only an approval
  writes the number. A Liga-Admin edits it directly instead - no request. Every step is a
  history entry (`pass_number_requested/approved/rejected`, a direct edit as `updated`) and a
  request records a notification for the league. The player edit form and pass-number page let a team request
  pass-number, jersey-number and marker changes in one pending request
  (`jersey_number_requested/approved/rejected` for the team's jersey number,
  `markers_requested/approved/rejected` for A/J); the roster list shows the A and J columns
  (for team users/staff) and a pending-change badge beside the player's name until the request
  is decided. The decision page lists one row per change with the previous and requested value.
  The league inbox also uses path status URLs and shows the deciding user (masked for anonymous
  visitors), and a decision records a notification for the team account.
- **Import interface (Phase 10)**: `roster.service.import_service` defines the swappable adapter
  protocol (`RosterImportAdapter`, `ImportRow`), preview (marks pass numbers that already exist)
  and transactional apply (creates `Person`, `Player` and `Playerlist`, writes `imported`
  history, binds a `SidelineRole` when supplied, reports jersey collisions/invalid rows, dedupes
  by pass number). The roster page links **Spieler importieren**
  (`/roster/team/<id>/season/<season>/import/`, `roster.edit`); no production adapter is wired
  yet, so the page shows the friendly **Import noch nicht verfügbar** stub.
- **Spielberichtsbogen markers A / 2 / J (Phase 11, #3035)**: `Player.foreigner_marker` is the
  "A" marker (§68/§98; the §68 No. 3/4 exceptions are left unflagged) and `Player.has_youth_pass`
  is the "J" marker (§16/§98, never derived from the birth year). `TeamRelationship.lower_teams`
  marks direct partner teams as lower teams of the Verein (subset of `additional_teams`, never
  an input to `club_groups`/§59). `league_admin.PlayerAdmin` and `TeamRelationshipAdmin` are the
  LEAGUE_ADMIN surface (guard enforces the subset); the create form lets a team manager set
  A/J while adding a player, and on the edit form a team manager requests later pass-number,
  jersey-number and marker changes while a league-scope `roster.edit` edits directly; changes
  enter the player history. The game sheet's "A" column is filled on screen and in print: A when
  `foreigner_marker`, J when `has_youth_pass`, 2 only for a borrowed player whose lender team id
  is in the displayed team's `lower_teams` (order A, J, 2, e.g. "AJ2"; blank when none).
  Passcheck shows both markers as badges on the player row and popup; `LeagueSeasonConfig`
  carries `max_foreigner_marker_players` (default 3, configurable) and passcheck exposes it on
  the team validator, so once that many A players are selected every other unselected A
  player is hard-blocked with a per-player "A-Spieler" error hint. The global/footer
  validation message is suppressed for that rule while other validator messages still show.
  The §55 "2" limit remains a later check.

## The alpha (historical)

The cutover ran as expand → migrate → alpha → contract. The parity harness
(`roster_parity_check`), its consumer audit and the rollback procedure existed for the alpha and
are documented, with their evidence, in [cutover.md](./cutover.md). They were deleted with the
frozen tables they compared against; there is no rollback any more.

## Out of scope (later phases)

Sideline passes (6), manual bans (7), the Wechselschluss §60b (8), pass-number approval (9),
the import connector interface (10) and the sheet markers (11) are delivered. A concrete
production import connector is out of scope; only the interface/stub is built. §57 and
automatic §16/§55 derivation are out of scope (Phase 11 records explicit flags and the
lower-team designation instead).
