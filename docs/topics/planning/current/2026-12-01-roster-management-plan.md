# Roster Management Implementation Plan (rev2, 2026-12-10)

> **Status:** Approved. rev2 aligns the 2026-12-01 plan with master `51f1f2be6`
> (RBAC `access`/`core.authz`, `gamedays/service/season.py`, R0-5 roster PUT gate,
> CI gates 8b–8i) and adopts **D26 two-sided transfer approval** (user decision
> 2026-12-10: option A).
> **Baseline:** `master` at `51f1f2be6` (2026-12-10). Branch `feat/roster-management`
> rebased onto it (`c54255c24` carries the rev1 plan; this rev2 supersedes it).
> **Origin:** https://github.com/dachrisch/leaguesphere.git
> **Rule book:** AFVD rules as quoted by the user (§16, §55, §57, §59, §60a, §60b, §62).
> **Source of the rules:** https://docs.google.com/document/d/1Jd5vgchp9M3cpBwhDND_OMcybw1mxgl-e3QiLNPWNQk
> **Companion plans (do not duplicate):** `2026-12-08-multi-tenant-rbac-overview.md`
> and the RBAC implementation/agent-execution plans. This plan builds the roster
> *feature*; RBAC builds the *permission substrate*. They meet at `core.authz.decide`.

> **For agentic workers:** REQUIRED SUB-SKILL: use `superpowers:subagent-driven-development`
> (recommended) or `superpowers:executing-plans`. Steps use checkbox (`- [ ]`) syntax.
> One `gh stack` layer per phase. This rev2 file lives in `.opencode/plan`; on agent
> switch, replace `docs/topics/planning/current/2026-12-01-roster-management-plan.md`
> with it and re-link the planning README.

**Goal:** Turn the calendar-year player list into a season-scoped roster with a guided
season carry-over, a **two-sided** staff/manager-approved transfer workflow with
on-the-fly Wechselsperren (§59/§60a/§60b), historicized player data, pass-number
approval, Sidelinepässe for non-players, and passcheck enforcement of bans and sideline
presence — all wired through the RBAC authorization port, built switched *off*.

**Architecture:** Evolve `passcheck` in place. `Playerlist` stays the roster row and gains
`season`, `left_reason`, `sideline_role`. New workflow models live in `passcheck`.
League settings go on `league_table.LeagueSeasonConfig`. Every permission choke point
calls `core.authz.decide(actor, action, obj, league, legacy=…)` with today's
`PermissionHelper` as the legacy thunk, so behaviour is unchanged until the RBAC
go-live switch. Season resolution delegates to `gamedays.service.season`. Eligibility
enforcement reuses the `validationError` contract the passcheck React app honours.
Layer law (`.importlinter`): `passcheck` may import `league_table`, `gamedays` and `core`
(downward) but **never `access`** (a higher sibling); authorization goes through
`core.authz` only.

**Tech Stack:** Django (pin in `pyproject.toml`), Django templates + crispy forms,
React/TypeScript (`passcheck/`, Context/hooks, `ls-client` with **generated** API types),
pytest with query assertions, vitest.

**Spec:** this document. §2 decisions are the contract.

---

## 1. Why, and what exists today

The roster page (`/passcheck/team/<id>/list/`) lists `Playerlist` rows whose
`joined_on`/`left_on` brackets the URL year — calendar-year based, not season based.
`Season` has name + slug only. Staff have a league/team season-rollover flow
(`gamedays/season_rollover_views.py`) and now a canonical season service
(`gamedays/service/season.py`), but nothing carries rosters over. Transfers are a stub.
Bans do not exist. RBAC now provides the action catalogue and the authorization port.

**Confirmed defects at baseline (fix in Phase 1):**

1. `PlayerlistUpdateForm` inherits `PlayerlistCreateForm.save()`, which always creates a new
   `Person` + `Player` on every save — every edit orphans the old identity.
2. `PlayerlistCommonMixin.form_valid` saves, then `CreateView` saves again — duplicate
   `Person`/`Player` on create.
3. `PlayerlistDeleteView` hard-deletes `Person`, cascading away `Player`, `Playerlist` and
   every `PlayerlistGameday` row.
4. `PlayerlistTransferView.test_func` refuses any player with an *approved* transfer —
   no second transfer ever.
5. A second "Transfer starten" POST while one is pending creates a duplicate pending row.

**What the system already gives us (reuse):**

- `validationError` disables selection in the passcheck React app (`PlayerModal.tsx`,
  `RosterTable.tsx`) — the ban enforcement hook.
- `PlayerlistGameday` = participation history keyed by the `Playerlist` row.
- Scorecard v2 / `gameevents` store the player as a **jersey number per game side** — no FK
  to `Player`; a transfer keeping `Person`/`Player` cannot lose those stats.
- `TeamRelationship` = club grouping (agreed).
- `EligibilityRule` encodes league direction: `(league=X, eligible_in=Y)` ⇒ Y is higher.
- **`core.authz`**: `Actor`, `decide`, `can`, `scopes_for`, `current_actor`, `active_league`.
- **`access.actions`**: `roster.read`, `roster.edit`, `transfer.approve`, `passcheck.read`,
  `passcheck.run` (scopes LEAGUE/TEAM); presets LEAGUE_ADMIN and TEAM_MANAGER hold them;
  rollout area `rosters`.
- **`gamedays.service.season`**: `current_season(league)` (slug-ordered),
  `current_league_ids(team)`, `teams_for(league, season)`.
- **R0-5 PUT gate** `PasscheckRosterAPIView._may_write_roster` (D28): staff, gameday author,
  or a playing/officiating team account may PUT; the comment marks it as the legacy thunk
  that `can()` replaces in R3-5.
- Permission helpers: `gamedays.service.team_permission.PermissionHelper`,
  `gamedays.service.team_permission_decorators.get_user_request_permission`.

---

## 2. Decisions (agreed; rev2 updates marked)

1. **Approach A:** evolve `passcheck` in place; no new `roster` app, no big-bang migration.
2. **Season is an explicit FK** on `Playerlist`, backfilled from the year logic (reversible).
3. **(rev2)** Season resolution **delegates to `gamedays.service.season`**; seasons rank by
   **slug** (not name). `RosterSeasonService` is a thin team-facing wrapper.
4. **`TeamRelationship` = Verein** for "no transfer within the same club".
5. **Upward within the club is not a transfer** (§59) via `EligibilityRule` direction;
   unknown/downward/same-league = transfer with ban.
6. **§16 Nr. 2** only for youth teams whose club has no adult team; automatic age-class
   detection deferred; staff override covers it. **(rev2)** D27: youth leagues are separate
   leagues — a league-name/`EligibilityRule` heuristic may assist later, not required v1.
7. **Ban counting = Spieltage of the receiving team**; config empty = §60a default (next
   Spieltag); explicit value floored at 1, 3 for adult males (male, age ≥ 19 by year
   difference); optional youth value, never below 1.
8. **§57 tackle/flag** out of scope (one discipline).
9. **§55 upward-play** stays in `EligibilityRule` — untouched.
10. **Wechselschluss (§60b)** included (Phase 8): nullable deadline (empty → 31 May), staff
    hardship override + mandatory note.
11. **Ban reference date = transfer initiation** (`created_at`, §62).
12. **Ban computed on the fly**, never batched. A `PlayerBan` link row is created at
    completion; effective end derived from schedule + config unless `end_date` is set.
13. **Email is an interface only** (`NotificationService` + recorded notifications);
    recipient on `LeagueSeasonConfig.staff_notification_email`.
14. **Import is an interface only** (adapter + preview/confirm; stub until access exists).
15. **Sidelinepässe** = `Playerlist` rows with `sideline_role != null`; no jersey; pass number
    stays; staff-managed `SidelineRole` list (Option A) seeded with common roles + Sonstiges.
16. **Sideline scope v1:** add/edit/leave/carry-over + presence; no sideline transfer workflow;
    disciplinary bans are person-level so they cover sideline too.
17. **History:** field-level old→new diffs + workflow events, actor + timestamp, visible to
    staff and the team user.
18. **(rev2 — replaces old #18)** **Permissions go through `core.authz.decide`.** Every roster/
    transfer/passcheck choke point calls
    `decide(Actor(user=request.user), action, obj, league, legacy=<today's PermissionHelper check>)`.
    Built **off**: the legacy thunk decides today; the RBAC go-live switches it to `can()`.
    `passcheck` imports `core.authz` only, never `access`. Role mapping (RBAC presets):
    Liga-Admin = league-scope `roster.edit`/`transfer.approve`; Teammanager = team-scope
    `roster.edit`/`transfer.approve`; Scorekeeper = `passcheck.run`. "Staff" in the UI copy
    means Liga-Admin (or platform admin) once switched on.
19. **(rev2 — NEW, user decision A)** **Two-sided transfer approval (D26).** The sending
    Teammanager initiates and confirms the release (Landesverband text); the receiving
    Teammanager accepts; a Liga-Admin may approve/override at league scope. The player moves
    only when the receiving side accepts or a Liga-Admin completes it. Notifications go to
    the receiving managers and the Liga-Admin.

---

## 3. Rule mapping

| Rule | Behavior | Phase |
|---|---|---|
| §59 | Same club (TeamRelationship) + upward (EligibilityRule) → no transfer; else transfer. | 4 |
| §60a | After season start + prior roster eligibility this season → ban N Spieltage of receiving team (config/floor/youth). Not additive. | 4 |
| §60b | After league deadline (empty → 31 May): no eligibility for rest of season for prior-eligible players; hardship override + note. | 8 |
| §62 | Reference date = transfer `created_at`. | 4 |
| §16 Nr.1/2 | Same-club youth→adult covered by §59; Nr.2 via staff override in v1. | 4 |
| §57 / §55 | Out of scope. | — |
| §147 (manual) | Staff disciplinary ban, mandatory note, free-text rule reference, person-level, date range. | 7 |
| **D26 (RBAC)** | **Two-sided transfer approval.** | 3 |

---

## 4. Data model

### 4.1 `passcheck.models`

```python
class Playerlist(models.Model):
    # existing: team, player, jersey_number, joined_on, left_on, gamedays
    season = models.ForeignKey("gamedays.Season", on_delete=models.PROTECT,
                               null=True, blank=True, related_name="roster_entries")
    left_reason = models.CharField(max_length=20, blank=True, default="", choices=[
        ("retired", "Hat aufgehört zu spielen"),
        ("team_change", "Hat das Team gewechselt"),
        ("other", "Sonstiges")])
    sideline_role = models.ForeignKey("SidelineRole", on_delete=models.PROTECT,
                                      null=True, blank=True, related_name="roster_entries")
```

```python
class PlayerlistTransfer(models.Model):
    # existing: created_at, current_team, new_team, approved_by, approval_date, status, note
    season = models.ForeignKey("gamedays.Season", on_delete=models.PROTECT,
                               null=True, blank=True, related_name="transfers")
    # sending side (release)
    initiated_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True,
                                     related_name="initiated_transfers")
    team_confirmed_at = models.DateTimeField(null=True, blank=True)
    release_note = models.TextField(blank=True, default="")
    # receiving side (acceptance) — D26 two-sided
    accepted_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name="accepted_transfers")
    accepted_at = models.DateTimeField(null=True, blank=True)
    acceptance_note = models.TextField(blank=True, default="")
    # final completing actor = receiving manager OR liga-admin override (existing
    # approved_by/approval_date/note record the decision; rejection uses them too)
    hardship_note = models.TextField(blank=True, default="")  # §60b override (Phase 8)
```

Completion rule: `status="approved"` and the player moves when **`accepted_by` is set**
(receiving acceptance) **or** a Liga-Admin completes it (`approved_by` set at league scope
without `accepted_by`). `status="rejected"` records the decider in `approved_by` + `note`.

```python
class PlayerBan(models.Model):
    BAN_TYPES = [("transfer", "Wechselsperre"), ("disciplinary", "Sperre")]
    player = models.ForeignKey(Player, on_delete=models.CASCADE, related_name="bans")
    ban_type = models.CharField(max_length=20, choices=BAN_TYPES)
    transfer = models.ForeignKey(PlayerlistTransfer, on_delete=models.SET_NULL,
                                 null=True, blank=True, related_name="transfers_ban")
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)   # override / manual end
    note = models.TextField(blank=True, default="")
    rule_reference = models.CharField(max_length=255, blank=True, default="")
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    lifted_at = models.DateTimeField(null=True, blank=True)
```

```python
class PlayerHistoryEntry(models.Model):
    ACTIONS = [
        ("created", "Angelegt"), ("updated", "Bearbeitet"),
        ("left", "Ausgetreten"), ("reactivated", "Zurückgekehrt"),
        ("transfer_release_confirmed", "Transfer freigegeben"),
        ("transfer_accepted", "Transfer angenommen"),
        ("transferred", "Transferiert"),
        ("pass_number_requested", "Passnummer beantragt"),
        ("pass_number_approved", "Passnummer genehmigt"),
        ("pass_number_rejected", "Passnummer abgelehnt"),
        ("ban_set", "Sperre verhängt"),
        ("ban_overridden", "Sperre angepasst"),
        ("ban_lifted", "Sperre aufgehoben"),
        ("imported", "Importiert"),
        ("season_carried_over", "Saison übernommen"),
    ]
    player = models.ForeignKey(Player, on_delete=models.CASCADE, related_name="history")
    playerlist = models.ForeignKey(Playerlist, on_delete=models.SET_NULL,
                                   null=True, blank=True, related_name="history")
    actor = models.ForeignKey(User, on_delete=models.SET_NULL, null=True)
    action = models.CharField(max_length=40, choices=ACTIONS)
    changes = models.JSONField(default=dict)   # {"field": {"old": ..., "new": ...}}
    note = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class PassNumberChangeRequest(models.Model):
    STATUS = [("pending", "Ausstehend"), ("approved", "Genehmigt"), ("rejected", "Abgelehnt")]
    playerlist = models.ForeignKey(Playerlist, on_delete=models.CASCADE,
                                   related_name="pass_number_requests")
    old_number = models.CharField(max_length=20)
    new_number = models.CharField(max_length=20)
    status = models.CharField(max_length=20, choices=STATUS, default="pending")
    requested_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True,
                                     related_name="pass_number_requests")
    decided_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name="decided_pass_number_requests")
    note = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    decided_at = models.DateTimeField(null=True, blank=True)


class SidelineRole(models.Model):
    name = models.CharField(max_length=50, unique=True)
    sort_order = models.PositiveSmallIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["sort_order", "name"]


class SidelinePresence(models.Model):
    playerlist = models.ForeignKey(Playerlist, on_delete=models.CASCADE,
                                   related_name="sideline_presence")
    gameday = models.ForeignKey("gamedays.Gameday", on_delete=models.CASCADE)
    present = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["playerlist", "gameday"],
                                               name="unique_sideline_presence_per_gameday")]


class NotificationRecord(models.Model):
    kind = models.CharField(max_length=40)            # "transfer_initiated", ...
    recipient = models.EmailField(blank=True, default="")
    subject = models.CharField(max_length=255)
    body = models.TextField()
    status = models.CharField(max_length=20, default="recorded")  # recorded|no_recipient
    created_at = models.DateTimeField(auto_now_add=True)
```

### 4.2 `league_table.LeagueSeasonConfig` additions

`staff_notification_email` (EmailField, blank, default ""),
`transfer_ban_gamedays` (PositiveSmallIntegerField, null, blank, default None),
`transfer_ban_gamedays_youth` (PositiveSmallIntegerField, null, blank, default None),
`transfer_deadline` (DateField, null, blank, default None).
Help texts: email = "Empfänger für Transfer-/Passnummer-Benachrichtigungen";
ban gamedays = "Wechselsperre in Spieltagen. Leer = nächster Spieltag (§60a). Mindestens 1,
bei männlichen Erwachsenen mindestens 3."; youth = "Verkürzte Wechselsperre für Jugendspieler
(§60a). Leer = wie oben."; deadline = "Wechselschluss (§60b). Leer = 31. Mai."

### 4.3 Migrations (sequential)

| App | Migration | Content |
|---|---|---|
| passcheck | 0010 | `left_reason`, `PlayerHistoryEntry` |
| passcheck | 0011 | `Playerlist.season` |
| passcheck | 0012 | backfill season (reversible; slug-year match, else NULL legacy) |
| passcheck | 0013 | transfer two-sided fields (`initiated_by`, `team_confirmed_at`, `release_note`, `accepted_by`, `accepted_at`, `acceptance_note`, `season`) |
| passcheck | 0014 | `NotificationRecord` |
| passcheck | 0015 | `PlayerBan` |
| passcheck | 0016 | `SidelineRole`, `Playerlist.sideline_role`, `SidelinePresence`, seed |
| passcheck | 0017 | `PassNumberChangeRequest` |
| passcheck | 0018 | `PlayerlistTransfer.hardship_note` |
| league_table | next | email (P3), ban fields (P4), deadline (P8) |

Backfill: match `Season.slug`/name containing `joined_on.year`; ties → greatest slug; none →
NULL (legacy year fallback). Reverse → NULL.

---

## 5. Service interfaces (locked names)

```python
# passcheck/service/roster_authz.py  (NEW rev2 — the only place passcheck touches authz)
from core.authz import Actor, decide
def roster_edit_allowed(request, playerlist, league=None) -> bool:
    return decide(Actor(user=request.user), "roster.edit", obj=playerlist, league=league,
                  legacy=lambda: PermissionHelper.has_staff_or_user_permission(
                      request, playerlist.team_id))
def transfer_release_allowed(request, playerlist, league=None) -> bool: ...   # transfer.approve, sending team
def transfer_accept_allowed(request, new_team, league=None) -> bool: ...      # transfer.approve, receiving team
def transfer_league_allowed(request, league) -> bool: ...                     # transfer.approve, league scope
def passcheck_run_allowed(request, gameday, league=None) -> bool: ...         # passcheck.run; legacy=_may_write_roster

# passcheck/service/history_service.py
class RosterHistoryService:
    @staticmethod
    def record(actor, action, player, playerlist=None, changes=None, note="") -> PlayerHistoryEntry: ...

# passcheck/service/roster_season_service.py  (rev2: delegates to gamedays.service.season)
class RosterSeasonService:
    @staticmethod
    def seasons_for_team(team) -> QuerySet[Season]: ...   # SeasonLeagueTeam, order_by("-slug")
    @staticmethod
    def current_season(team) -> Season | None: ...        # newest slug season the team appears in
    @staticmethod
    def roster_for(team, season) -> QuerySet[Playerlist]: ...

# passcheck/service/season_carryover_service.py
class SeasonCarryoverService:
    @staticmethod
    def source_season(team, target) -> Season | None: ...
    @staticmethod
    def preview(team, target) -> list[CarryoverCandidate]: ...
    @staticmethod
    def apply(team, target, ids, actor, joined_on) -> dict: ...

# passcheck/service/transfer_service.py  (rev2: two-sided)
class TransferService:
    def __init__(self, playerlist, new_team, user, note=None): ...
    def initiate(self, confirmed: bool) -> PlayerlistTransfer: ...   # sending release
    def accept(self, note: str = "") -> PlayerlistTransfer: ...      # receiving acceptance -> moves player
    def league_approve(self, note: str = "") -> PlayerlistTransfer: ...  # liga-admin override -> moves player
    def reject(self, note: str) -> PlayerlistTransfer: ...

# passcheck/service/transfer_ban_service.py
class TransferClassifier:
    @staticmethod
    def classify(playerlist, new_team) -> tuple[bool, str]: ...
class TransferBanService:
    def __init__(self, transfer): ...
    def quote(self) -> BanQuote: ...   # config league via current_league_ids(new_team) ∩ transfer.season
class BanQuery:
    @staticmethod
    def active_bans(team, on_date, player_ids=None) -> dict[int, str]: ...

# passcheck/service/transfer_deadline_service.py
class TransferDeadlineService:
    @staticmethod
    def deadline_for(league, season) -> date: ...
    @staticmethod
    def check(league, season, on_date) -> DeadlineCheck: ...

# passcheck/service/notification_service.py  (interface only)
class NotificationService:
    @staticmethod
    def transfer_initiated(transfer) -> NotificationRecord | None: ...   # to receiving managers + liga-admin
    @staticmethod
    def transfer_decided(transfer) -> NotificationRecord | None: ...
    @staticmethod
    def pass_number_decided(request) -> NotificationRecord | None: ...

# passcheck/service/import_service.py  (interface only)
class RosterImportAdapter(Protocol):
    def fetch_candidates(self, team, season) -> list[ImportCandidate]: ...
class RosterImportService:
    def __init__(self, adapter): ...
    def preview(self, team, season) -> dict: ...
    def apply(self, team, season, candidates, actor, joined_on) -> dict: ...
```

```python
@dataclass
class BanQuote:
    is_transfer: bool
    ban_gamedays: int
    ban_end: date | None
    first_eligible_gameday: date | None
    rule_reference: str
    reason: str
    overridden: bool

@dataclass
class CarryoverCandidate:
    playerlist: Playerlist
    preselected: bool

@dataclass
class DeadlineCheck:
    is_open: bool
    deadline: date
    rule_reference: str

@dataclass
class ImportCandidate:
    first_name: str
    last_name: str
    year_of_birth: int
    sex: int
    pass_number: str
    sideline_role: str | None = None
```

---

## 6. UI/UX map

### Roster page — `/passcheck/team/<pk>/list/` (season-scoped)

Season selector replaces the year filter; carry-over banner when the current season has no
rows. Tabs **Spieler / Sideline**; "Ausgetretene anzeigen" toggle. Ban badge expandable with
rule reference, reason, end, first eligible gameday. Every row links to history.

### Transfer — two-sided (D26)

```
Sending Teammanager:  Transfer → Neues Team [Team B ▾]
  ☐ Hiermit bestätige ich, dass mein Landesverband über den Transfer informiert ist …
  [Transfer freigeben]      → status "Freigegeben – wartet auf Annahme durch Team B"

Receiving Teammanager inbox:  Max Mustermann (#9, Pass 12345) von Team A
  Freigegeben am … von …   Sperre-Vorschau: 2 Spieltage bis 12.04. (§60a)
  [Annehmen]  [Ablehnen]  + Notiz

Liga-Admin:  kann jederzeit genehmigen/ablehnen (Override), sieht beide Seiten.
```

Roster rows show "Transfer freigegeben → Team B" (sending) and "Transfer-Eingang von Team A"
(receiving). Both sides see status, dates, notes, ban preview.

### Passcheck — sideline panel (Phase 6)

Presence checkboxes per gameday, "x von y anwesend", saved with the roster PUT (inherits the
R0-5 gate). Banned sideline people show the ban message and can't be ticked.

---

## 7. Phases

Each phase = one `gh stack` layer / PR group, independently testable. "Phase acceptance" is
the staging demo script.

### Phase 1 — Identity fix, soft delete, history foundation

**Files:** modify `passcheck/forms.py`, `passcheck/views.py`, `passcheck/models.py`,
roster + playerlist templates; create `passcheck/service/history_service.py`,
`passcheck/service/roster_authz.py`, leave form + history templates; migration 0010.
New view code goes in focused modules if `views.py` would cross 900 lines
(`scripts/check_source_size_budget.py`).
**Tests:** `test_player_identity.py`, `test_player_leave.py`, `test_history.py`; extend
`test_forms_save_contract.py`.

- [ ] Failing test: update keeps `person.pk`/`player.pk`; one Person after update.
- [ ] Run → fail.
- [ ] Implement `PlayerlistUpdateForm.save` (write existing person/player; ignore pass_number
      until Phase 9); remove the duplicate save in `PlayerlistCommonMixin.form_valid`.
- [ ] Failing test: create writes exactly one Person/Player/Playerlist (counts + assertNumQueries).
- [ ] Run → implement → pass.
- [ ] Failing tests: leave sets `left_on`+`left_reason` without deleting; reason required;
      reactivate clears leave and keeps `PlayerlistGameday`.
- [ ] Implement `PlayerlistLeaveView`/`PlayerlistReactivateView` (POST), routes
      `player/<pk>/leave/`, `player/<pk>/reactivate/`; old delete URL redirects to leave.
      Permission via `roster_authz.roster_edit_allowed`.
- [ ] Implement `PlayerHistoryEntry` + `RosterHistoryService.record`; hook create/update/
      leave/reactivate; history page visible to the team user and staff.
- [ ] Verify (gates §9) + commit `feat(passcheck): keep player identity, soft-delete roster entries`.

**Acceptance:** edit twice → same identity, stats intact; delete → row stays with date+reason;
reactivate → active, old gameday history listed.

### Phase 2 — Season-scoped roster + carry-over wizard

**Files:** modify models, `passcheck_service.py`, `views.py`, `urls.py`, roster template;
create `roster_season_service.py`, `season_carryover_service.py`, carry-over template;
migrations 0011/0012; docs `features/roster-management/overview.md`.
**Tests:** `test_roster_season.py`, `test_season_carryover.py`.

- [ ] Failing tests: current season via `gamedays.service.season` (slug order); roster excludes
      other seasons; legacy NULL-season row uses year fallback.
- [ ] Implement `RosterSeasonService` delegating to `gamedays.service.season`;
      `PasscheckService.get_roster(team_id, season=None)`; new route
      `team/<pk>/list/season/<season_id>/`; legacy year URL redirects.
- [ ] Failing tests: preview preselects active source-season players; apply creates target rows
      copying jersey; skips existing; reports jersey collision; writes history; source = latest
      prior season.
- [ ] Implement `SeasonCarryoverService` (idempotent apply, `joined_on`=POST date).
- [ ] View + template: banner + wizard (checkboxes, count summary, confirm). Route
      `team/<pk>/season/<season_id>/carryover/`. Permission `roster.edit`.
- [ ] Docs + verify + commit `feat(passcheck): season-scoped rosters with guided carry-over`.

**Acceptance:** create season 2027 via rollover → banner → wizard 23/25 preselected → deselect
one → 2027 has 22; 2026 unchanged and browsable.

### Phase 3 — Two-sided transfer workflow (no bans yet)

**Files:** modify models (transfer fields), `forms.py`, `views.py`, transfer form + inbox
templates, `passcheck_service.py` (history aggregation), `league_table` models/forms (email);
create `notification_service.py`, `roster_authz` transfer helpers; migrations 0013/0014 +
league_table email; **delete** `passcheck/service/repositories/`.
**Tests:** rewrite `test_transfer_service.py`; add `test_transfer_workflow.py`,
`test_notification_service.py`, `test_player_history_across_rows.py`,
`test_transfer_authz.py`.

- [ ] Failing tests — release: `initiate(confirmed=False)` raises; sets `initiated_by`,
      `team_confirmed_at`, `season`; duplicate pending rejected; notification recorded for the
      receiving league's `staff_notification_email`.
- [ ] Implement `TransferService.initiate` (no repositories); permission
      `transfer_release_allowed`; notify receiving managers + liga-admin.
- [ ] Failing tests — acceptance: `accept` sets `accepted_by/at`, status approved, moves player
      (same `Player`, target season), `left_on` on source; `league_approve` completes without
      acceptance; `reject` records decider+note; second transfer allowed after first approved;
      view blocks duplicate pending.
- [ ] Implement `accept`/`league_approve`/`reject` with `select_for_update` + status re-check;
      permissions `transfer_accept_allowed` / `transfer_league_allowed`. Remove the
      approved-transfer `test_func` block.
- [ ] Failing test: `get_player_gamedays` aggregates across roster rows (3 old + 1 new = 4).
- [ ] Implement aggregation by `player_id`; history page shows every row with team/season.
- [ ] Form + templates: Landesverband checkbox (`confirm_landesverband`, required on release);
      keep N1 `commit=False` contract test green; inbox shows release + acceptance + override,
      dates, notes, status tabs.
- [ ] Notification interface: `RecordingBackend` writes `NotificationRecord`; recipient from
      receiving league+season config (empty → `no_recipient`); no SMTP import.
- [ ] Help topic (`add-help-topic` skill) for the two-sided flow + screenshot.
- [ ] Verify + commit `feat(passcheck): two-sided transfer workflow with notification interface`.

**Acceptance:** sending manager releases (checkbox required) → receiving manager sees inbox +
recorded email → accepts → player moves, both rosters keep stats/history → later second
transfer works; liga-admin can override.

### Phase 4 — On-the-fly ban calculation + transparency

**Files:** modify `league_table` models/forms, passcheck models/views/forms/urls,
`transfer_service.py` (create ban on completion), roster + inbox + transfer templates;
create `transfer_ban_service.py`, ban override template; migrations 0015 + league_table bans.
**Tests:** `test_transfer_classification.py`, `test_transfer_ban.py`, `test_ban_override.py`.

- [ ] Failing tests — §59 classification (same-club upward no transfer; downward/other club
      transfer; no relationship → transfer).
- [ ] Implement `TransferClassifier` (club group via TeamRelationship; upward via EligibilityRule).
- [ ] Failing tests — §60a quote (default next gameday; explicit value; floor 3 adult male;
      youth value; no prior roster → none; no scheduled gameday → open end; first eligible =
      next after ban; awarded gameday counts; schedule change moves end).
- [ ] Implement `TransferBanService.quote`: reference `created_at`; season started = first
      gameday date ≤ reference; prior eligibility = earlier roster/gameday this season;
      receiving gamedays = `Gameday.objects.filter(gameinfo__gameresult__team=new_team,
      date__gte=reference).distinct().order_by("date")`; config league via
      `current_league_ids(new_team)` ∩ `transfer.season`; N floored; missing config → default.
- [ ] Failing tests — ban row created on completion; override sets `end_date` + mandatory note;
      override reflected in quote + history; lift clears.
- [ ] Implement `PlayerBan` creation in `accept`/`league_approve`; `BanOverrideForm` (staff/
      liga-admin via `roster.edit` league scope) at `ban/<pk>/override/`; lift `ban/<pk>/lift/`.
- [ ] Transparency UI: roster badge both teams, expandable rule/reason/end/forecast; inbox ban
      preview. Flat query counts (precompute quotes in one pass).
- [ ] Verify + commit `feat(passcheck): compute Wechselsperren on the fly with staff override`.

**Acceptance:** prior-eligible transfer → receiving roster "Gesperrt bis <Spieltag>" + rule +
forecast; same-club upward → no ban; override with note changes end, visible to both; reschedule
moves the end with no data change.

### Phase 5 — Ban enforcement in passcheck

**Files:** modify `passcheck_service.py` (ban map), `api/serializers.py`
(`RosterValidationSerializer`), `src/common/types.ts` (alias generated ls-client types),
`PlayerModal.tsx`, `RosterTable.tsx`.
**Tests:** `test_ban_enforcement.py`; extend `PlayerModal.test.tsx`.

- [ ] Failing backend tests: banned player gets `validationError` on the gameday; ban applies to
      youth/female (exemption-proof); expired ban not reported.
- [ ] Implement: `BanQuery.active_bans(team, gameday.date, playerlist_ids)` once in
      `get_roster_with_validation`; serializer returns ban message **before** the validator
      chain; `RosterSerializer.ALL_FIELD_VALUES` gains `player__id`. Copy:
      `"Gesperrt bis {date} ({rule}). Erster spielberechtigter Spieltag: {date}."`
- [ ] Failing frontend test: ban `validationError` → disabled select + message.
- [ ] Implement (reuse existing error box; no hand-written API types — alias/Pick ls-client).
- [ ] Verify backend + frontend gates + commit `feat(passcheck): block banned players in the passcheck`.

**Acceptance:** banned player (also youth/female) can't be selected; after ban end, selectable.

### Phase 6 — Sidelinepässe + presence

**Files:** modify models/forms/views/urls, `passcheck_service.py`, `season_carryover_service.py`,
`api/views.py` + `api/serializers.py`, roster + playerlist templates; create sideline form
template, migration 0016; frontend `SidelinePanel.tsx` + types + tests.
**Tests:** `test_sideline_roster.py`, `test_sideline_presence.py`.

- [ ] Failing tests: sideline entry without jersey; not counted in player strength; passcheck
      player list excludes sideline; roster splits players/sideline.
- [ ] Implement `SidelineRole` + seed (Trainer, Physio, Mannschaftsarzt, Betreuer, Cheerleader,
      Social-Media, Sonstiges), `Playerlist.sideline_role`; strength/eligibility filter
      `sideline_role__isnull=True`.
- [ ] Failing tests: PUT persists sideline presence per gameday, replaced on PUT; banned sideline
      shows ban message. **The PUT inherits the R0-5 `_may_write_roster` gate** — wrap it with
      `passcheck_run_allowed` (legacy = `_may_write_roster`); add tests mirroring
      `test_roster_put_gate.py` for the sideline payload.
- [ ] Implement `SidelinePresence` + API GET/PUT extension.
- [ ] Frontend `SidelinePanel` (checkboxes, "x von y anwesend"), saved with roster PUT; generated
      types; tests + eslint.
- [ ] Carry-over includes sideline entries (extend Phase 2 tests).
- [ ] Help topic + docs; verify + commit `feat(passcheck): Sidelinepässe with gameday presence check`.

**Acceptance:** add physio (no jersey) → under Sideline, not in strength; passcheck tick 3/5,
save, reopen shows 3/5; banned sideline can't be ticked; outsider PUT still 403.

### Phase 7 — Manual disciplinary bans

**Files:** modify forms/views/urls, roster + history templates; create ban form template.
**Tests:** `test_manual_ban.py`.

- [ ] Failing tests: staff/liga-admin ban with note+end; team user cannot; note required; blocks
      passcheck with note; lift ends it.
- [ ] Implement staff-only (`roster.edit` league scope) `player/<pk>/ban/` (start default today,
      end required, note required, free-text rule reference); `PlayerBan` + history; lift.
- [ ] Verify + commit `feat(passcheck): staff disciplinary bans with mandatory note`.

**Acceptance:** ban for unsportsmanlike conduct → badge+note, passcheck blocked until end; lift →
playable; history shows set/lift.

### Phase 8 — Wechselschluss (§60b)

**Files:** modify `league_table` models/forms, `transfer_service.py`, `transfer_ban_service.py`,
forms + transfer templates; create `transfer_deadline_service.py`; league_table deadline
migration; passcheck 0018 (`hardship_note`).
**Tests:** `test_transfer_deadline.py`.

- [ ] Failing tests: empty config → 31 May; after deadline blocks prior-eligible; before-first-
      roster allowed; hardship override requires note + allows; ban and deadline independent.
- [ ] Implement `TransferDeadlineService`; block in `initiate`/`accept`/`league_approve` with §60b
      message; liga-admin hardship checkbox + mandatory note (`hardship_note`) + history.
- [ ] UI: deadline + blocked state in transfer form; override visible in inbox.
- [ ] Verify + commit `feat(passcheck): enforce Wechselschluss with staff hardship override`.

**Acceptance:** past deadline → prior-eligible blocked with §60b reason; new player passes;
hardship override with note allows, visible in inbox.

### Phase 9 — Pass-number approval

**Files:** modify forms/views/urls, playerlist + roster templates; create requests inbox
template; migration 0017.
**Tests:** `test_pass_number_workflow.py`.

- [ ] Failing tests: team user change → pending request, stored number unchanged; staff/liga-admin
      direct edit changes number; approval updates player+request; rejection keeps old + note;
      duplicate pending rejected.
- [ ] Implement: non-staff differing `pass_number` → keep stored + create request (UI "Änderung
      beantragt: alt → neu"); privileged direct edit; inbox approve/reject + note + history +
      notification. Permission `roster.edit` (team request / league decision).
- [ ] Roster "Passnummer-Änderung offen" marker.
- [ ] Verify + commit `feat(passcheck): staff-approved pass number changes`.

**Acceptance:** team edits → pending, old number shown; liga-admin approves → new number,
history both; direct edit → no request.

### Phase 10 — Import pipeline (interface only)

**Files:** create `import_service.py`, preview template; modify views/urls/roster template/forms.
**Tests:** `test_import_service.py`, `test_import_view.py`; docs import section.

- [ ] Failing tests (fake adapter): preview marks existing pass numbers + new; apply creates
      Person/Player/Playerlist + history; sideline role creates sideline entry; null adapter
      raises `ImportNotConfigured`; apply idempotent on pass number.
- [ ] Implement protocol + dataclass + service (dedupe by pass number; transaction; no buggy forms).
- [ ] View + template: "Spieler importieren" (roster.edit), preview checkboxes, apply; null adapter
      → friendly "Import noch nicht verfügbar".
- [ ] Verify + commit `feat(passcheck): roster import pipeline with swappable adapter`.

**Acceptance:** fake adapter → 2 existing + 3 new preview → import 3 with history; production
wiring shows the friendly stub message.

---

## 8. Review focus

1. **Concurrent transfer decisions** — two actors accepting/overriding the same pending transfer
   must not double-move; `select_for_update` + status re-check in `accept`/`league_approve`.
2. **Missing `LeagueSeasonConfig`** — defaults (ban 1 Spieltag, no recipient, deadline 31 May),
   never raise.
3. **Legacy NULL-season rows** — year fallback; carry-over must not drop them.
4. **Crafted POSTs** — disabled transfer fields / readonly pass number enforced server-side.
5. **Jersey collisions** — reactivation/carry-over report, not crash (NULL exempt).
6. **(rev2) Authorization off/shadow/on** — every choke point uses `decide` with a correct legacy
   thunk; a missing policy registration must fail loudly, not silently allow.
7. **(rev2) PUT gate** — sideline presence writes inherit `_may_write_roster`; an outsider or a
   team playing on another gameday gets 403 with no DB change.

---

## 9. Verification gates per phase

```bash
pytest passcheck league_table gamedays -v
black .
python3 scripts/check_scope_coverage.py
python3 scripts/check_app_boundaries.py --root .
pip install import-linter==2.17 && lint-imports
python3 scripts/check_branch_coverage.py --coverage coverage.json --base origin/master --shard <shard>
python3 scripts/check_query_assertions.py --base origin/master            # 8b (diff-scoped)
python3 scripts/check_source_size_budget.py --base origin/master          # 8c (new files <=900)
pip install radon==6.0.1 && python3 scripts/check_complexity_budget.py --base origin/master  # 8d
python3 scripts/check_frontend_boundaries.py --base origin/master         # 8f
python3 scripts/check_event_literals.py                                   # 8g
uv run python scripts/check_openapi_schema.py                             # 8i (regenerate --update if needed)
python3 scripts/check_generated_types.py                                  # 8i
cd passcheck && npm run verify                                            # tests + eslint + diff branch gate (8a/8e/8h)
```

Frontend: alias/Pick `ls-client` generated API types (no hand-written interfaces under generated
names — ESLint `noHandWrittenApiTypes`); event names from the vocabulary. Staging via
`./container/deploy.sh stage`; walk the phase acceptance script. No manual prod edits.

---

## 10. Delivery workflow

Per the roadmap §5: refine each phase if it grows; implement in a worktree as a `gh stack`
(one layer per phase); signed conventional commits (`git commit -s`); PRs ready for review;
CI green incl. the gates above; staging verification; the agent never merges. Completed plans
move to `docs/topics/planning/history/`. **Coordinate with the RBAC stack:** this plan consumes
`core.authz`/`access.actions` (already merged) and must not re-implement permission wiring that
RBAC R3/R5 owns; build off, switch on with the RBAC go-live.

---

## 11. Out of scope (agreed)

§57; §55; automatic §16 youth detection; real SMTP; concrete import connector; sideline transfer
workflow; per-league staff scoping beyond the RBAC substrate; season date ranges; re-implementing
RBAC R3/R5 permission wiring (consume `decide`, don't duplicate).

---

## 12. Requirement traceability

| Requirement | Phase |
|---|---|
| Current roster per season (entity) | 2 |
| Guided carry-over, preselected, deselectable | 2 |
| Delete = mark left + date; return keeps stats | 1 |
| Leave reasons | 1 |
| Pass number via approval; privileged direct edit | 9 |
| Transfer confirmation (Landesverband) | 3 |
| **Two-sided approval (D26)** | 3 |
| Transfer bug fixed; no stats loss | 1 + 3 |
| On-the-fly Wechselsperre + floor | 4 |
| Editable ban + mandatory note + rule reference | 4 |
| Ban transparent to receiving team | 4 |
| First-eligible-gameday forecast | 4 |
| Email interface + config field | 3 |
| Decider sees home/receiving team, dates, notes | 3 |
| Historicized changes (field-level) | 1 + all |
| Scorecard v2 stats survive transfers | 3 |
| Manual disciplinary bans | 7 |
| Ban implications in passcheck | 5 |
| Clean up transfer repositories | 3 |
| Sidelinepässe + managed roles | 6 |
| Sideline presence in passcheck | 6 |
| Import interface | 10 |
| **RBAC authorization port wiring (off)** | all (roster_authz) |
| **Season service delegation** | 2 |
| **Roster PUT gate inheritance** | 6 |
