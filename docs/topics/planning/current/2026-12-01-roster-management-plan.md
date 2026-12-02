# Roster Management Implementation Plan (2026-12-01)

> **Status:** Approved 2026-12-01. Implementation not started.
> **Baseline:** `master` at `a213b351` (2026-12-01). Re-validated against the
> `fix: honour the base contracts of eligibility rules and form saves` (N1),
> the `core` kernel + `.importlinter` layers (N2) and `packages/ls-client` (Phase 4).
> **Rule book:** AFVD rules as quoted by the user (§16, §55, §57, §59, §60a, §60b, §62).
> **Source of the rules:** https://docs.google.com/document/d/1Jd5vgchp9M3cpBwhDND_OMcybw1mxgl-e3QiLNPWNQk

> **For agentic workers:** REQUIRED SUB-SKILL: use `superpowers:subagent-driven-development`
> (recommended) or `superpowers:executing-plans` to implement this plan task-by-task.
> Steps use checkbox (`- [ ]`) syntax for tracking. One `gh stack` layer per phase.

**Goal:** Turn the current calendar-year player list into a season-scoped roster with a
guided season carry-over, a staff-approved transfer workflow with on-the-fly
Wechselsperren (§59/§60a/§60b), historicized player data, pass-number approval,
Sidelinepässe for non-players, and passcheck enforcement of bans and sideline presence.

**Architecture:** Evolve `passcheck` in place. `Playerlist` stays the roster row and gains
`season`, `left_reason` and `sideline_role`. New workflow models live in `passcheck`
(`PlayerlistTransfer` extended, `PlayerBan`, `PassNumberChangeRequest`, `PlayerHistoryEntry`,
`SidelineRole`, `SidelinePresence`, `NotificationRecord`). League-level settings go on
`league_table.LeagueSeasonConfig`. Eligibility enforcement plugs into the existing
`validationError` contract the passcheck React app already honours. The layer contracts of
`.importlinter` are respected: `passcheck` may import `league_table` and `gamedays`
(downward), never the reverse; app-agnostic helpers go to `core`.

**Tech Stack:** Django (current pin in `pyproject.toml`), Django templates + crispy forms,
React/TypeScript (`passcheck/`, Context/hooks, `ls-client` HTTP package), pytest with
query assertions, vitest.

**Spec:** this document. The decisions in §2 are the contract; they were agreed with the
user on 2026-12-01 and are not reopened by implementers.

---

## 1. Why, and what exists today

The roster page (`/passcheck/team/<id>/list/`) lists every `Playerlist` row whose
`joined_on`/`left_on` brackets the URL year — it is calendar-year based, not season based.
`Season` exists as an entity (name + slug only) and staff already have a league/team
season-rollover flow (`gamedays/season_rollover_views.py`), but nothing carries rosters
over. Transfers exist but are a stub workflow. Bans do not exist at all.

**Confirmed defects at baseline (fix in Phase 1, do not "refactor around" them):**

1. `PlayerlistUpdateForm` inherits `PlayerlistCreateForm.save()`, which always creates a new
   `Person` + `Player` on every save. Every edit reassigns the roster row to a new identity
   and orphans the old one.
2. `PlayerlistCommonMixin.form_valid` calls `form.save()` and then `CreateView` calls it
   again — every "add player" writes two `Person`s and two `Player`s (one orphaned).
3. `PlayerlistDeleteView` hard-deletes `Person`, cascading away `Player`, `Playerlist` and
   every `PlayerlistGameday` participation row.
4. `PlayerlistTransferView.test_func` refuses any player with an *approved* transfer —
   a previously transferred player can never transfer again.
5. A second "Transfer starten" POST while one is pending creates a duplicate pending row.

**What the system already gives us (reuse, do not rebuild):**

- `validationError` on a roster player disables selection in the passcheck React app
  (`PlayerModal.tsx`, `RosterTable.tsx`) — the enforcement hook for bans.
- `PlayerlistGameday` is participation history keyed by the `Playerlist` row.
- Scorecard v2 / `gameevents` store the player as a **jersey number per game side** — no FK
  to `Player`; a transfer that keeps the `Person`/`Player` rows cannot lose those stats.
- `TeamRelationship` ("zugehörige Teams") is the club grouping (agreed).
- `EligibilityRule` encodes league direction: a rule `(league=X, eligible_in=Y)` means the
  players of X may play in Y — i.e. Y is the higher league.
- `gamedays.service.team_permission.PermissionHelper` and
  `gamedays.service.team_permission_decorators.get_user_request_permission` are the
  permission helpers (moved out of `league_manager` by N2).

---

## 2. Decisions (agreed 2026-12-01 — do not reopen)

1. **Approach A:** evolve `passcheck` in place. No new `roster` app, no big-bang migration
   of `Playerlist`/`PlayerlistGameday`.
2. **Season is an explicit FK** on `Playerlist`, backfilled from the existing year logic
   (reversible). No date ranges on `Season` in this project.
3. **Seasons for a team** come from `SeasonLeagueTeam` (existing name ordering convention),
   with fallbacks: latest gameday season, then latest `Season`.
4. **`TeamRelationship` = Verein** (club) for "no transfer within the same club".
5. **Upward within the club is not a transfer** (§59): decided via `EligibilityRule`
   direction. Unknown direction or downward/same league = transfer with ban.
6. **§16 Nr. 2** (youth team whose club has no adult team → adult team of another club) applies
   only to youth teams without an adult club team. Automatic age-class detection is **deferred**;
   staff override covers it in v1.
7. **Ban counting = Option A (Spieltage of the receiving team)**; the opening-clause floor is
   enforced: config **empty** = §60a default (next Spieltag), an **explicit** value is a
   deviation floored at 1 Spieltag, 3 for adult males (male, age ≥ 19 by the existing
   year-difference convention). Optional youth value (§60a shortening), never below 1.
8. **No seat at the table for §57** (tackle/flag separation) in v1 — one discipline.
9. **§55 upward-play rules stay in `EligibilityRule`** — untouched by this plan.
10. **Wechselschluss (§60b) included** (Phase 8): nullable deadline on `LeagueSeasonConfig`,
    empty → 31 May; staff hardship override with mandatory note.
11. **Ban reference date = transfer initiation timestamp** (`PlayerlistTransfer.created_at`,
    §62 "Eingang des vollständigen Antrags").
12. **Ban is always computed on the fly.** No batch, no cron. A `PlayerBan` row is created
    once at transfer approval as a link; its effective end is derived from the receiving
    team's schedule and the config unless a staff member set `end_date`.
13. **Email is an interface only.** `NotificationService` + recorded notifications; SMTP
    wiring lands when the infrastructure exists. Recipient lives on
    `LeagueSeasonConfig.staff_notification_email`.
14. **Import is an interface only.** Adapter protocol + preview/confirm pipeline; concrete
    backend connector when access exists.
15. **Sidelinepässe** use the same `Playerlist` row with `sideline_role != null` (null =
    player). No jersey number. Pass number stays. Managed `SidelineRole` list is
    **staff-editable** (Option A), seeded with common roles plus "Sonstiges".
16. **Sideline scope v1:** add/edit/leave/carry-over + presence check. No transfer workflow
    for sideline people; disciplinary bans apply to the person, so they cover sideline too.
17. **History granularity:** field-level old→new diffs for identity/roster changes plus
    workflow events (transfer, ban, pass number, import, carry-over), each with actor and
    timestamp, visible to staff and the team user.
18. **Permissions unchanged:** team user = `Team.name == request.user.username`; staff =
    `is_staff` (staff act instance-wide).

---

## 3. Rule mapping (what the code implements)

| Rule | Behavior in this plan | Phase |
|---|---|---|
| §59 Vereins-/Teamwechsel | Same club (TeamRelationship) + upward (`EligibilityRule`) → no transfer. Downward / same league / other club → transfer. | 4 |
| §60a Wechselsperren | After season start and with prior roster eligibility this season → ban for N Spieltage of the receiving team (config; floor; youth). Not additive. | 4 |
| §60b Wechselschluss | After the league deadline (empty → 31 May): no eligibility for the rest of the season for players with prior eligibility; hardship override with note. | 8 |
| §62 Fristen | Reference date = transfer initiation (`created_at`). | 4 |
| §16 Nr. 1/2 | Same-club youth→adult is covered by §59 (upward). §16 Nr. 2 only for youth teams without an adult club team — staff override in v1. | 4 (override) |
| §57 Tackle/Flag | Out of scope. | — |
| §55 / ,1 upward play | Out of scope (existing `EligibilityRule`). | — |
| §147 Sperrstrafen (manual bans) | Staff disciplinary ban with mandatory note and free-text rule reference; person-level, date range. | 7 |

---

## 4. Data model

### 4.1 `passcheck.models` — changes and additions

```python
class Playerlist(models.Model):
    # existing: team, player, jersey_number, joined_on, left_on, gamedays
    season = models.ForeignKey(
        "gamedays.Season", on_delete=models.PROTECT,
        null=True, blank=True, related_name="roster_entries",
        help_text="Saison, zu der dieser Rostereintrag gehört",
    )
    left_reason = models.CharField(
        max_length=20, blank=True, default="",
        choices=[
            ("retired", "Hat aufgehört zu spielen"),
            ("team_change", "Hat das Team gewechselt"),
            ("other", "Sonstiges"),
        ],
    )
    sideline_role = models.ForeignKey(
        "SidelineRole", on_delete=models.PROTECT,
        null=True, blank=True, related_name="roster_entries",
        help_text="Null = Spieler, gesetzt = Sideline-Person",
    )
```

```python
class PlayerlistTransfer(models.Model):
    # existing: created_at, current_team, new_team, approved_by, approval_date,
    #           status, note
    initiated_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True,
                                     related_name="initiated_transfers")
    team_confirmed_at = models.DateTimeField(null=True, blank=True)
    season = models.ForeignKey("gamedays.Season", on_delete=models.PROTECT,
                               null=True, blank=True, related_name="transfers")
    hardship_note = models.TextField(blank=True, default="")  # §60b staff override (Phase 8)
```

```python
class PlayerBan(models.Model):
    BAN_TYPES = [("transfer", "Wechselsperre"), ("disciplinary", "Sperre")]
    player = models.ForeignKey(Player, on_delete=models.CASCADE, related_name="bans")
    ban_type = models.CharField(max_length=20, choices=BAN_TYPES)
    transfer = models.ForeignKey(PlayerlistTransfer, on_delete=models.SET_NULL,
                                 null=True, blank=True, related_name="transfers_ban")
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True, help_text="Override bzw. manuelles Ende")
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
    changes = models.JSONField(default=dict)  # {"field": {"old": ..., "new": ...}}
    note = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
```

```python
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
```

```python
class SidelineRole(models.Model):
    name = models.CharField(max_length=50, unique=True)
    sort_order = models.PositiveSmallIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["sort_order", "name"]
```

```python
class SidelinePresence(models.Model):
    playerlist = models.ForeignKey(Playerlist, on_delete=models.CASCADE,
                                   related_name="sideline_presence")
    gameday = models.ForeignKey("gamedays.Gameday", on_delete=models.CASCADE)
    present = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["playerlist", "gameday"],
                                               name="unique_sideline_presence_per_gameday")]
```

```python
class NotificationRecord(models.Model):
    kind = models.CharField(max_length=40)            # "transfer_initiated", ...
    recipient = models.EmailField(blank=True, default="")
    subject = models.CharField(max_length=255)
    body = models.TextField()
    status = models.CharField(max_length=20, default="recorded")  # recorded|no_recipient
    created_at = models.DateTimeField(auto_now_add=True)
```

### 4.2 `league_table.models.LeagueSeasonConfig` — additions

```python
staff_notification_email = models.EmailField(
    blank=True, default="",
    help_text="Empfänger für Transfer-/Passnummer-Benachrichtigungen",
)
transfer_ban_gamedays = models.PositiveSmallIntegerField(
    null=True, blank=True, default=None,
    help_text="Wechselsperre in Spieltagen. Leer = nächster Spieltag (§60a). "
              "Mindestens 1, bei männlichen Erwachsenen mindestens 3.",
)
transfer_ban_gamedays_youth = models.PositiveSmallIntegerField(
    null=True, blank=True, default=None,
    help_text="Verkürzte Wechselsperre für Jugendspieler (§60a). Leer = wie oben.",
)
transfer_deadline = models.DateField(
    null=True, blank=True, default=None,
    help_text="Wechselschluss (§60b). Leer = 31. Mai.",
)
```

### 4.3 Migrations

| App | Migration | Content |
|---|---|---|
| `passcheck` | `0010_playerlist_left_reason_playerhistoryentry` | `left_reason`, `PlayerHistoryEntry` |
| `passcheck` | `0011_playerlist_season` | `season` FK |
| `passcheck` | `0012_backfill_playerlist_season` | data migration (reversible) |
| `passcheck` | `0013_playerlisttransfer_workflow` | `initiated_by`, `team_confirmed_at`, `season` |
| `passcheck` | `0014_notificationrecord` | `NotificationRecord` |
| `passcheck` | `0015_playerban` | `PlayerBan` |
| `passcheck` | `0016_sideline` | `SidelineRole`, `Playerlist.sideline_role`, `SidelinePresence`, seed data |
| `passcheck` | `0017_passnumberchangerequest` | `PassNumberChangeRequest` |
| `passcheck` | `0018_playerlisttransfer_hardship_note` | `hardship_note` (§60b, Phase 8) |
| `league_table` | next | `staff_notification_email` (Phase 3), ban fields (Phase 4), `transfer_deadline` (Phase 8) |

Backfill rule (`0012`): for each `Playerlist`, pick the `Season` whose name contains
`joined_on.year`; if several, the one with the lexicographically greatest name (existing
season ordering); if none, create/lookup a Season named `str(year)` **only if** the
migration is run after a staff-created season set exists — otherwise leave `season = NULL`
(legacy rows), which the roster service treats with the old year logic. Reverse: set
`season = NULL`.

---

## 5. Service interfaces (locked names)

```python
# passcheck/service/history_service.py
class RosterHistoryService:
    @staticmethod
    def record(actor, action: str, player: Player, playerlist: Playerlist | None = None,
               changes: dict | None = None, note: str = "") -> PlayerHistoryEntry: ...

# passcheck/service/roster_season_service.py
class RosterSeasonService:
    @staticmethod
    def seasons_for_team(team: Team) -> QuerySet[Season]: ...
    @staticmethod
    def current_season(team: Team) -> Season | None: ...
    @staticmethod
    def roster_for(team: Team, season: Season) -> QuerySet[Playerlist]: ...

# passcheck/service/season_carryover_service.py
@dataclass
class CarryoverCandidate:
    playerlist: Playerlist
    preselected: bool

class SeasonCarryoverService:
    @staticmethod
    def source_season(team: Team, target: Season) -> Season | None: ...
    @staticmethod
    def preview(team: Team, target: Season) -> list[CarryoverCandidate]: ...
    @staticmethod
    def apply(team: Team, target: Season, ids: list[int], actor, joined_on: date) -> dict: ...

# passcheck/service/transfer_service.py
class TransferService:
    def __init__(self, playerlist: Playerlist, new_team: Team, user: User,
                 note: str | None = None): ...
    def initiate(self, confirmed: bool) -> PlayerlistTransfer: ...
    def approve(self, note: str = "") -> PlayerlistTransfer: ...
    def reject(self, note: str) -> PlayerlistTransfer: ...

# passcheck/service/transfer_ban_service.py
@dataclass
class BanQuote:
    is_transfer: bool
    ban_gamedays: int
    ban_end: date | None
    first_eligible_gameday: date | None
    rule_reference: str
    reason: str
    overridden: bool

class TransferClassifier:
    @staticmethod
    def classify(playerlist: Playerlist, new_team: Team) -> tuple[bool, str]: ...

class TransferBanService:
    def __init__(self, transfer: PlayerlistTransfer): ...
    def quote(self) -> BanQuote: ...

class BanQuery:
    @staticmethod
    def active_bans(team: Team, on_date: date,
                    player_ids: list[int] | None = None) -> dict[int, str]: ...
    # -> {player_id: message for the roster/passcheck}

# passcheck/service/transfer_deadline_service.py
@dataclass
class DeadlineCheck:
    is_open: bool
    deadline: date
    rule_reference: str

class TransferDeadlineService:
    @staticmethod
    def deadline_for(league: League, season: Season | None) -> date: ...
    @staticmethod
    def check(league: League, season: Season | None, on_date: date) -> DeadlineCheck: ...

# passcheck/service/notification_service.py
class NotificationBackend(Protocol):
    def deliver(self, record: NotificationRecord) -> None: ...

class RecordingBackend:  # writes NotificationRecord, no SMTP
    ...

class NotificationService:
    @staticmethod
    def transfer_initiated(transfer: PlayerlistTransfer) -> NotificationRecord | None: ...
    @staticmethod
    def transfer_decided(transfer: PlayerlistTransfer) -> NotificationRecord | None: ...
    @staticmethod
    def pass_number_decided(request: PassNumberChangeRequest) -> NotificationRecord | None: ...

# passcheck/service/import_service.py
@dataclass
class ImportCandidate:
    first_name: str
    last_name: str
    year_of_birth: int
    sex: int
    pass_number: str
    sideline_role: str | None = None

class RosterImportAdapter(Protocol):
    def fetch_candidates(self, team: Team, season: Season) -> list[ImportCandidate]: ...

class NullImportAdapter:
    def fetch_candidates(self, team, season): raise ImportNotConfigured(...)

class RosterImportService:
    def __init__(self, adapter: RosterImportAdapter): ...
    def preview(self, team: Team, season: Season) -> dict: ...
    def apply(self, team: Team, season: Season, candidates: list[ImportCandidate],
              actor, joined_on: date) -> dict: ...
```

---

## 6. UI/UX map

### Roster page — `/passcheck/team/<pk>/list/` (season-scoped)

```
Roster  Herren 1 — Saison 2027 ▾            [+ Spieler]  [+ Sideline-Person]
[Spieler] [Sideline]                         [Ausgetretene anzeigen]
Trikot  Name              Pass    Saison   Status
7       Max Mustermann    12345   2027     ✅ spielberechtigt
9       Alex Beispiel     12346   2027     ⛔ Gesperrt bis 12.04. (§60a) ▾
                                             Grund: Transfer von Team B am 01.03.
                                             Nächster spielberechtigter Spieltag: 19.04.
—       Anna Schmidt      S-778   2027     Sideline: Physio
—       Tom Muster        12350   2027     Ausgetreten am 15.02. — Hat das Team gewechselt
```

- Season selector replaces the year filter; a season with no roster shows the carry-over banner.
- Ban badge is expandable: rule reference, reason, computed end, first eligible gameday.
- Left rows stay visible (greyed) behind "Ausgetretene anzeigen", with reason and date.
- Every row links to history (timeline page/tab, staff and team user see it).

### Transfer dialog — `/passcheck/player/<pk>/transfer/`

```
Transfer: Max Mustermann (#9, Pass 12345)  →  Neues Team [Team B ▾]
☐ Hiermit bestätige ich, dass mein Landesverband über den Transfer informiert ist
  und die entsprechenden Schritte eingeleitet hat, damit der Pass an das neue Team
  überführt werden kann.
[Transfer beantragen]        (Staff: [Genehmigen] [Ablehnen] + Notiz)
```

- Pending: roster row shows "Transfer beantragt → Team B" and the dialog shows
  "Transfer bereits in Arbeit" (no duplicate submit).
- Staff inbox `/passcheck/transfer/list/`: player, home team, receiving team, initiated at,
  confirmation timestamp, note, computed ban preview + rule reference, approve/reject + note.

### Passcheck screen — sideline panel (Phase 6)

```
Spieler (12)   … existing selection list …
Sideline (5)
  ☑ Anna Schmidt   Physio        Pass 12345
  ☐ Max Müller     Trainer       Pass 12346
  ☑ Lisa Weber     Cheerleader   Pass 12347
  "3 von 5 anwesend" — gespeichert mit der Verifikation
```

---

## 7. Phases

Each phase is one `gh stack` layer / PR group. Every phase leaves the system usable and
independently testable (the "Phase acceptance" line is the demo script for staging).

### Phase 1 — Identity fix, soft delete, history foundation

**Files:**
- Modify: `passcheck/forms.py`, `passcheck/views.py`, `passcheck/models.py`,
  `passcheck/templates/passcheck/roster_list.html`,
  `passcheck/templates/passcheck/forms/playerlist_form.html`
- Create: `passcheck/service/history_service.py`,
  `passcheck/templates/passcheck/forms/playerlist_leave_form.html`,
  `passcheck/templates/passcheck/player_history.html`
- Create: `passcheck/migrations/0010_playerlist_left_reason_playerhistoryentry.py`
- Tests: `passcheck/tests/test_player_identity.py`, `passcheck/tests/test_player_leave.py`,
  `passcheck/tests/test_history.py`; extend `passcheck/tests/test_forms_save_contract.py`

**Interfaces:**
- Produces: `Playerlist.left_reason`, `PlayerHistoryEntry`,
  `RosterHistoryService.record(...) -> PlayerHistoryEntry`.

- [ ] **Step 1: Failing test — update keeps identity**

```python
def test_update_keeps_person_and_player(self):
    form = PlayerlistUpdateForm(data={...}, instance=playerlist,
                                initial={"user": team_user})
    assert form.is_valid(), form.errors
    person_pk, player_pk = playerlist.player.person.pk, playerlist.player.pk
    saved = form.save()
    assert saved.player.pk == player_pk
    assert saved.player.person.pk == person_pk
    assert Person.objects.count() == 1
```

- [ ] **Step 2: Run it and watch it fail** — `pytest passcheck/tests/test_player_identity.py -v`
  (expect new `Person`/`Player` ids).

- [ ] **Step 3: Implement** — `PlayerlistCreateForm.save` keeps creating; add
  `PlayerlistUpdateForm.save(commit=True)` that writes the existing `person` and `player`
  (fields: first_name, last_name, year_of_birth, sex; ignore `pass_number` until Phase 9 —
  keep the stored value). Remove the duplicate save from
  `PlayerlistCommonMixin.form_valid` (just `return super().form_valid(form)`).

- [ ] **Step 4: Failing test — create writes exactly one identity**

Assert one `Person`, one `Player`, one `Playerlist` after a create POST (query-count test
with `assertNumQueries`, and plain counts).

- [ ] **Step 5: Run, implement, run** — pass both tests.

- [ ] **Step 6: Failing tests — soft delete**

```python
def test_leave_sets_date_and_reason_without_deleting():
    response = client.post(reverse("passcheck-player-leave", args=[pl.pk]),
                           {"reason": "retired", "left_on": "2026-12-01"})
    pl.refresh_from_db()
    assert pl.left_on == date(2026, 12, 1)
    assert pl.left_reason == "retired"
    assert Player.objects.filter(pk=pl.player.pk).exists()

def test_leave_requires_reason():  # POST without reason -> 200 with form error
def test_reactivate_clears_leave_and_keeps_history():
    assert PlayerlistGameday.objects.filter(playerlist=pl).count() == 3
```

- [ ] **Step 7: Implement leave/reactivate** — `PlayerlistLeaveView` (POST) and
  `PlayerlistReactivateView` (POST) in `passcheck/views.py`, routes
  `player/<int:pk>/leave/`, `player/<int:pk>/reactivate/` in `passcheck/urls.py`
  (constant names `PASSCHECK_PLAYER_LEAVE`, `PASSCHECK_PLAYER_REACTIVATE`). Replace the
  delete button in the roster template; keep the old delete URL as a redirect to `leave`
  for bookmark compatibility.

- [ ] **Step 8: Implement history** — model + `RosterHistoryService.record`, called from
  create/update/leave/reactivate. Test: two edits produce two entries with old/new values
  and the actor; history is visible on `/passcheck/player/<pk>/history/` for the team user
  of that team and for staff.

- [ ] **Step 9: Verification** — `pytest passcheck -v`, `black .`,
  `python3 scripts/check_scope_coverage.py`.

- [ ] **Step 10: Commit** — `feat(passcheck): keep player identity on edit, soft-delete roster entries`

**Phase acceptance (test in the UI):** edit a player twice → same Person/Player, jersey and
history intact; delete → row remains with "Gegangen am" + reason; reactivate → row active,
old gameday history still listed.

---

### Phase 2 — Season-scoped roster + carry-over wizard

**Files:**
- Modify: `passcheck/models.py`, `passcheck/service/passcheck_service.py`,
  `passcheck/views.py`, `passcheck/urls.py`,
  `passcheck/templates/passcheck/roster_list.html`
- Create: `passcheck/service/roster_season_service.py`,
  `passcheck/service/season_carryover_service.py`,
  `passcheck/templates/passcheck/season_carryover.html`
- Create: `passcheck/migrations/0011_playerlist_season.py`, `0012_backfill_playerlist_season.py`
- Tests: `passcheck/tests/test_roster_season.py`, `passcheck/tests/test_season_carryover.py`
- Docs: `docs/topics/features/roster-management/overview.md`

**Interfaces:**
- Consumes: `Playerlist.season` (Phase 1 model changes), `SeasonLeagueTeam`.
- Produces: `RosterSeasonService.*`, `SeasonCarryoverService.*`, URL
  `passcheck-roster-list-for-season` (`team/<int:pk>/list/season/<int:season_id>/`).

- [ ] **Step 1: Failing tests — season resolution**

```python
def test_current_season_uses_season_league_team():
def test_current_season_falls_back_to_latest_gameday_season():
def test_roster_for_season_excludes_other_seasons():
def test_legacy_row_without_season_still_uses_year_filter():
```

- [ ] **Step 2: Run → fail.**

- [ ] **Step 3: Implement** `RosterSeasonService`; change `PasscheckService.get_roster` to
  accept `season: Season | None = None` and filter
  `Q(season=season) | Q(season__isnull=True, joined_on__year__lte=year, ...)` for legacy
  rows. RosterView resolves the season from the URL (new season route) or the current one;
  the legacy year URL redirects to the matching/current season.

- [ ] **Step 4: Failing tests — carry-over preview/apply**

```python
def test_preview_preselects_all_active_players_of_source_season():
def test_apply_creates_rows_in_target_season_and_copies_jersey_number():
def test_apply_skips_players_already_in_target_season():
def test_apply_reports_jersey_collision_instead_of_crashing():
def test_apply_writes_history_entry_per_player():
def test_source_season_is_the_latest_prior_season():
```

- [ ] **Step 5: Implement** `SeasonCarryoverService`; preview = source-season entries that
  were active at season end (`left_on is null or left_on >= source season start`), all
  preselected; left entries listed but deselected. Apply is idempotent, skips existing,
  `joined_on` = POST date (default today), writes `season_carried_over`.

- [ ] **Step 6: View + template** — banner on the roster page when the current season has no
  rows but a source season does; wizard page with checkboxes, count summary
  ("23 von 25 Spielern übernommen"), confirm button. Route
  `team/<int:pk>/season/<int:season_id>/carryover/` (GET preview, POST apply).

- [ ] **Step 7: Documentation** — add `docs/topics/features/roster-management/overview.md`
  (season model, wizard, rollover link) and link it in `docs/topics/features/` index.

- [ ] **Step 8: Verification and commit** — as Phase 1; commit
  `feat(passcheck): season-scoped rosters with guided carry-over`.

**Phase acceptance:** staff create season 2027 through the existing rollover → roster page
shows the carry-over banner → wizard preselected 23/25 → deselect one → 2027 roster has 22
(plus the deselected one absent); 2026 remains browsable and unchanged.

---

### Phase 3 — Transfer workflow without bans

**Files:**
- Modify: `passcheck/models.py` (transfer fields), `passcheck/forms.py`,
  `passcheck/views.py`, `passcheck/templates/passcheck/forms/playerlist_transfer_form.html`,
  `passcheck/templates/passcheck/playerlist_transfer_list.html`,
  `passcheck/service/passcheck_service.py` (player history aggregation),
  `league_table/models.py` + `league_table/forms.py` (email field)
- Create: `passcheck/service/notification_service.py`,
  `passcheck/migrations/0013_playerlisttransfer_workflow.py`,
  `passcheck/migrations/0014_notificationrecord.py`,
  `league_table/migrations/00XX_leagueseasonconfig_staff_notification_email.py`
- Delete: `passcheck/service/repositories/` (all three files)
- Tests: rewrite `passcheck/tests/service/test_transfer_service.py`, add
  `passcheck/tests/test_transfer_workflow.py`, `passcheck/tests/test_notification_service.py`,
  `passcheck/tests/test_player_history_across_rows.py`

**Interfaces:**
- Consumes: `RosterHistoryService` (Phase 1), `Playerlist.season` (Phase 2).
- Produces: `TransferService.initiate/approve/reject`,
  `NotificationService.transfer_initiated/transfer_decided`,
  `LeagueSeasonConfig.staff_notification_email`.

- [ ] **Step 1: Failing tests — initiate**

```python
def test_initiate_requires_confirmation():
    with pytest.raises(ValidationError):
        TransferService(playerlist, new_team, team_user).initiate(confirmed=False)

def test_initiate_sets_initiator_and_confirmation_timestamp():
def test_initiate_rejects_duplicate_pending_transfer():
def test_initiate_records_notification_for_config_email():
```

- [ ] **Step 2: Run → fail.**

- [ ] **Step 3: Implement** — rewrite `TransferService` without repositories:
  `initiate(confirmed)` validates confirmation and duplicates, sets `initiated_by`,
  `team_confirmed_at`, `season` (playerlist season or current), creates the pending row and
  the notification; `approve` takes `select_for_update()` on the pending row and re-checks
  `status`, then sets status/decider/date, `left_on` on the source row, creates the target
  `Playerlist` row (same `Player`, target season) and writes history; `reject` sets status
  and note. Delete `TransferRepository`/`PlayerlistRepository` and their imports.

- [ ] **Step 4: Failing tests — repeat transfer + duplicate guard in the view**

```python
def test_second_transfer_is_allowed_after_first_was_approved():
def test_view_blocks_a_second_pending_transfer():
```

Remove the `test_func` check for approved transfers; replace with a pending-only guard.

- [ ] **Step 5: Failing test — history survives a transfer**

```python
def test_player_games_include_rows_from_before_and_after_transfer():
    # 3 gamedays on the old roster row, 1 on the new one -> 4 in get_player_gamedays
```

Change `PasscheckService.get_player_gamedays` to aggregate by `player_id` across all
`Playerlist` rows; history page shows every row with its team/season.

- [ ] **Step 6: Form + templates + inbox** — confirmation checkbox
  (`confirm_landesverband: BooleanField(required=True)` with the exact text from §6);
  keep the existing N1 `commit=False` contract test green; inbox shows initiated date,
  confirmation timestamp, note, and staff approve/reject with note. Closed transfers are
  listed with their status (filter tabs).

- [ ] **Step 7: Notification interface** — `RecordingBackend` writes `NotificationRecord`;
  `NotificationService` resolves the recipient from the receiving team's league + season
  `LeagueSeasonConfig.staff_notification_email` (empty → `status="no_recipient"`); body
  contains player, pass number, home team, receiving team, initiation date, confirmation,
  note. No SMTP import anywhere.

- [ ] **Step 8: Help topic** — add/update the in-app help per the `add-help-topic` skill
  (transfer flow, confirmation text, staff inbox) with a screenshot.

- [ ] **Step 9: Verification and commit** — `pytest passcheck league_table -v`, `black .`,
  scope-coverage; commit `feat(passcheck): staff-approved transfer workflow with notification interface`.

**Phase acceptance:** team user starts a transfer → checkbox required, row shows "Transfer
beantragt"; the notification is recorded with the configured email; staff sees home team,
receiving team, dates, note; approves → player moves to the receiving roster, both rosters
keep their stats/history; a later second transfer is possible.

---

### Phase 4 — On-the-fly ban calculation and transparency

**Files:**
- Modify: `league_table/models.py`, `league_table/forms.py`, `passcheck/models.py`,
  `passcheck/views.py`, `passcheck/forms.py`, `passcheck/urls.py`,
  `passcheck/service/transfer_service.py` (create the ban row on approval),
  `passcheck/templates/passcheck/roster_list.html`,
  `passcheck/templates/passcheck/playerlist_transfer_list.html`,
  `passcheck/templates/passcheck/forms/playerlist_transfer_form.html`
- Create: `passcheck/service/transfer_ban_service.py`,
  `passcheck/templates/passcheck/forms/ban_override_form.html`
- Migrations: `passcheck/migrations/0015_playerban.py`,
  `league_table/migrations/00XX_leagueseasonconfig_transfer_bans.py`
- Tests: `passcheck/tests/service/test_transfer_classification.py`,
  `passcheck/tests/service/test_transfer_ban.py`, `passcheck/tests/test_ban_override.py`

**Interfaces:**
- Consumes: `EligibilityRule`, `TeamRelationship`, `LeagueSeasonConfig`, `Gameresult`.
- Produces: `TransferClassifier.classify`, `TransferBanService.quote`, `BanQuery.active_bans`,
  `PlayerBan`, roster/inbox ban fields.

- [ ] **Step 1: Failing tests — classification (§59)**

```python
def test_same_club_upward_is_not_a_transfer():   # EligibilityRule path exists
def test_same_club_downward_is_a_transfer():
def test_other_club_is_a_transfer():
def test_without_team_relationship_is_a_transfer():
```

- [ ] **Step 2: Implement** `TransferClassifier`: club group = the `TeamRelationship` whose
  `team` or `additional_teams` contains the sending team; upward iff an `EligibilityRule`
  exists with `league=sending club league` and `eligible_in=receiving club league`; no
  group or unknown direction → transfer.

- [ ] **Step 3: Failing tests — §60a quote**

```python
def test_default_is_next_gameday_of_receiving_team():
def test_explicit_config_value_is_used():
def test_explicit_zero_or_one_for_adult_male_is_floored_to_three():
def test_youth_config_overrides_but_never_below_one():
def test_no_prior_roster_this_season_means_no_ban():
def test_no_scheduled_gameday_yields_open_end_and_no_forecast():
def test_first_eligible_gameday_is_the_one_after_the_ban():
def test_awarded_gameday_counts():           # gameday with Gameresult rows
def test_schedule_change_moves_the_computed_end():  # quote is not persisted
```

- [ ] **Step 4: Implement** `TransferBanService.quote`:
  - reference date = `transfer.created_at.date()`.
  - "season started" = first gameday date of the transfer season ≤ reference date.
  - "prior eligibility" = any `Playerlist` of the same player in the same season created
    before the transfer, or a `PlayerlistGameday` in that season.
  - receiving gamedays = `Gameday.objects.filter(gameinfo__gameresult__team=new_team,
    date__gte=reference_date).distinct().order_by("date")`.
  - N = config value (floored) or 1 when config empty; youth value when set; quote returns
    `ban_end = gamedays[N-1].date`, `first_eligible = gamedays[N].date`.
  - Config resolution: receiving team's league via its `TeamRelationship.league`, season via
    `transfer.season`; missing config → §60a default, never an exception.
  - rule reference: `"§60a Wechselsperren"`; no-transfer reason `"§59 – Aufrücken innerhalb des Vereins"`.

- [ ] **Step 5: Failing tests — ban row lifecycle + override**

```python
def test_approve_creates_transfer_ban_row():
def test_override_sets_end_date_and_requires_note():
def test_override_is_reflected_in_quote_and_history():
def test_lift_sets_lifted_at_and_quote_is_gone():
```

- [ ] **Step 6: Implement** — create `PlayerBan(ban_type="transfer", ...)` on approval;
  `BanOverrideForm` (end date + mandatory note, staff only) at
  `ban/<int:pk>/override/`; history `ban_overridden`; lift action `ban/<int:pk>/lift/`.

- [ ] **Step 7: Transparency UI** — roster badge (sending and receiving team), expandable
  details (rule reference, reason, end, first eligible gameday), transfer inbox preview
  ("Sperre: 2 Spieltage, bis 12.04., erster Spieltag 19.04. – §60a"). Keep query counts flat
  (`assertNumQueries`) — precompute quotes for the listed transfers/roster in one pass.

- [ ] **Step 8: Verification and commit** — commit
  `feat(passcheck): compute Wechselsperren on the fly with staff override`.

**Phase acceptance:** a transfer of a player with prior eligibility → receiving roster shows
"Gesperrt bis <Spieltag>" + rule + forecast; a same-club upward move shows no ban; staff
override with note changes the end date and is visible to both teams; rescheduling the
receiving team's next gameday moves the ban end without any data change.

---

### Phase 5 — Ban enforcement in passcheck

**Files:**
- Modify: `passcheck/service/passcheck_service.py` (build the ban map for the gameday),
  `passcheck/api/serializers.py` (`RosterValidationSerializer` ban message),
  `passcheck/src/common/types.ts`, `passcheck/src/components/PlayerModal.tsx`,
  `passcheck/src/components/RosterTable.tsx`
- Tests: `passcheck/tests/test_ban_enforcement.py`,
  `passcheck/src/components/__tests__/PlayerModal.test.tsx` (extend)

**Interfaces:**
- Consumes: `BanQuery.active_bans` (Phase 4).
- Produces: `validationError` text for banned players; no new endpoint.

- [ ] **Step 1: Failing backend test — banned player cannot be selected**

```python
def test_banned_player_gets_validation_error_on_the_gameday():
def test_ban_applies_to_youth_and_female_players():   # exemptions must not skip it
def test_ban_expired_before_the_gameday_is_not_reported():
```

Implement: in `get_roster_with_validation`, compute
`BanQuery.active_bans(team, gameday.date, playerlist_ids)` once; pass it in the serializer
context; `RosterValidationSerializer.get_validation_error` returns the ban message **before**
running the eligibility validators (this is what makes it exemption-proof). Message copy:
`"Gesperrt bis {date} ({rule_reference}). Erster spielberechtigter Spieltag: {date}."`
`RosterSerializer.ALL_FIELD_VALUES` gains `player__id` so the ban map can be keyed by player.

- [ ] **Step 2: Failing frontend test** — a player with a ban `validationError` renders
  disabled and shows the message (`PlayerModal` select button disabled, error box visible).

- [ ] **Step 3: Implement** — no new UI: the existing error box handles it; ensure the
  message is not stripped by `RosterValidationSerializer.to_representation` (ban errors are
  regular `validationError` values).

- [ ] **Step 4: Verification** — `pytest passcheck`, `npm --prefix passcheck run test:run`,
  `npm --prefix passcheck run eslint`, frontend branch-coverage gate.

- [ ] **Step 5: Commit** — `feat(passcheck): block banned players in the passcheck`.

**Phase acceptance:** select the banned player on gameday → button disabled with the ban
message (also for a youth/female player); after the ban end, selection works again.

---

### Phase 6 — Sidelinepässe (non-player roster entries + presence)

**Files:**
- Modify: `passcheck/models.py`, `passcheck/forms.py`, `passcheck/views.py`,
  `passcheck/urls.py`, `passcheck/service/passcheck_service.py`,
  `passcheck/service/season_carryover_service.py`,
  `passcheck/api/views.py`, `passcheck/api/serializers.py`,
  `passcheck/templates/passcheck/roster_list.html`,
  `passcheck/templates/passcheck/forms/playerlist_form.html`
- Create: `passcheck/templates/passcheck/forms/playerlist_sideline_form.html`,
  `passcheck/migrations/0016_sideline.py`
- Frontend: `passcheck/src/components/SidelinePanel.tsx`,
  `passcheck/src/common/types.ts`, `passcheck/src/utils/__tests__/sideline.test.ts`,
  `passcheck/src/components/__tests__/SidelinePanel.test.tsx`
- Tests: `passcheck/tests/test_sideline_roster.py`, `passcheck/tests/test_sideline_presence.py`
- Help: in-app help topic for Sidelinepässe with screenshot (`add-help-topic` skill).

**Interfaces:**
- Consumes: `Playerlist.sideline_role`, `Playerlist.season`.
- Produces: `SidelineRole`, `SidelinePresence`; roster API `sideline: [{id, name, role,
  pass_number, present}]`; PUT accepts `sideline: [{id, present}]`.

- [ ] **Step 1: Failing tests — model and roster split**

```python
def test_sideline_entry_can_be_added_without_jersey_number():
def test_sideline_entries_do_not_count_towards_player_strength():
def test_passcheck_player_list_excludes_sideline_entries():
def test_roster_page_lists_players_and_sideline_separately():
```

- [ ] **Step 2: Implement** — `SidelineRole` + seed data migration (Trainer, Physio,
  Mannschaftsarzt, Betreuer, Cheerleader, Social-Media, Sonstiges), `Playerlist.sideline_role`;
  roster query splits on `sideline_role__isnull`; player-strength and eligibility queries
  filter `sideline_role__isnull=True`.

- [ ] **Step 3: Failing tests — presence persistence**

```python
def test_put_roster_persists_sideline_presence():
def test_presence_is_scoped_per_gameday_and_replaced_on_put():
def test_banned_sideline_person_shows_ban_message():
```

Implement `SidelinePresence` + API GET/PUT extension; the PUT replaces the presence rows for
the gameday like the roster does for players; banned sideline entries carry
`validationError` (BanQuery covers all roster rows).

- [ ] **Step 4: Frontend** — `SidelinePanel` with checkboxes and "x von y anwesend", saved
  with the roster PUT; tests + `eslint`.

- [ ] **Step 5: Carry-over** — `SeasonCarryoverService` carries sideline entries too
  (extend the Phase 2 test suite with one sideline candidate).

- [ ] **Step 6: Help + docs** — help topic, `roster-management/overview.md` section.

- [ ] **Step 7: Verification and commit** — backend + frontend gates; commit
  `feat(passcheck): Sidelinepässe with gameday presence check`.

**Phase acceptance:** add a physio (no jersey, pass number) → appears under Sideline, not
in the player list/strength; passcheck shows the sideline panel, tick 3 of 5, save → reopen
shows 3 of 5; banned sideline person can't be ticked.

---

### Phase 7 — Manual disciplinary bans

**Files:**
- Modify: `passcheck/forms.py`, `passcheck/views.py`, `passcheck/urls.py`,
  `passcheck/templates/passcheck/roster_list.html`,
  `passcheck/templates/passcheck/player_history.html`
- Create: `passcheck/templates/passcheck/forms/player_ban_form.html`
- Tests: `passcheck/tests/test_manual_ban.py`

**Interfaces:**
- Consumes: `PlayerBan`, `BanQuery`, `RosterHistoryService`.
- Produces: staff ban form (`ban_type="disciplinary"`, `rule_reference`, `end_date`,
  mandatory `note`), lift action.

- [ ] **Step 1: Failing tests**

```python
def test_staff_can_ban_a_player_with_note_and_end_date():
def test_team_user_cannot_ban():
def test_ban_requires_a_note():
def test_manual_ban_blocks_passcheck_with_note():
def test_lift_ends_the_ban():
```

- [ ] **Step 2: Implement** — staff-only `player/<int:pk>/ban/` form
  (start date default today, end date required, note required, rule reference free text,
  e.g. "Unsportliches Verhalten"); creates `PlayerBan` + history `ban_set`; lift sets
  `lifted_at` + history `ban_lifted`; the roster shows the same badge with the note.

- [ ] **Step 3: Verification and commit** — commit
  `feat(passcheck): staff disciplinary bans with mandatory note`.

**Phase acceptance:** staff ban a player for unsportsmanlike conduct with an end date →
badge + note visible on the roster, passcheck blocks until the end date; lift → playable
immediately; history shows set/lift.

---

### Phase 8 — Wechselschluss (§60b)

**Files:**
- Modify: `league_table/models.py`, `league_table/forms.py`,
  `passcheck/service/transfer_service.py`, `passcheck/service/transfer_ban_service.py`,
  `passcheck/forms.py`, `passcheck/templates/passcheck/forms/playerlist_transfer_form.html`,
  `passcheck/templates/passcheck/playerlist_transfer_list.html`
- Create: `passcheck/service/transfer_deadline_service.py`
- Migrations: `league_table/00XX_leagueseasonconfig_transfer_deadline.py`
- Tests: `passcheck/tests/test_transfer_deadline.py`

**Interfaces:**
- Consumes: `LeagueSeasonConfig.transfer_deadline`, transfer classification.
- Produces: `TransferDeadlineService.check(...) -> DeadlineCheck`.

- [ ] **Step 1: Failing tests**

```python
def test_empty_config_deadline_is_may_31():
def test_transfer_after_deadline_is_blocked_for_prior_eligibility():
def test_transfer_after_deadline_before_first_roster_is_allowed():
def test_staff_hardship_override_requires_note_and_allows():
def test_ban_and_deadline_are_independent():
```

- [ ] **Step 2: Implement** — `deadline_for` (config date or 31 May of the transfer season's
  year); `initiate`/`approve` block with the §60b message and rule reference when
  `on_date > deadline` and prior eligibility exists; staff override checkbox + mandatory
  note (`PlayerlistTransfer.hardship_note` field — add to the migration) stores the
  justification and writes history.

- [ ] **Step 3: UI** — transfer form shows the deadline and a blocked state; staff inbox
  shows the hardship override.

- [ ] **Step 4: Verification and commit** — commit
  `feat(passcheck): enforce Wechselschluss with staff hardship override`.

**Phase acceptance:** with the deadline in the past, a player with prior eligibility is
blocked with the §60b reason; a new player without prior eligibility passes; the staff
override with note allows the transfer and is visible in the inbox.

---

### Phase 9 — Pass-number approval workflow

**Files:**
- Modify: `passcheck/forms.py`, `passcheck/views.py`, `passcheck/urls.py`,
  `passcheck/templates/passcheck/forms/playerlist_form.html`,
  `passcheck/templates/passcheck/roster_list.html`
- Create: `passcheck/templates/passcheck/pass_number_requests.html`,
  `passcheck/migrations/0017_passnumberchangerequest.py`
- Tests: `passcheck/tests/test_pass_number_workflow.py`

**Interfaces:**
- Consumes: `PlayerHistoryEntry`, `NotificationService`.
- Produces: `PassNumberChangeRequest`, staff inbox URL
  `passcheck-pass-number-requests`.

- [ ] **Step 1: Failing tests**

```python
def test_team_user_changing_pass_number_creates_pending_request():
def test_pending_request_leaves_the_stored_number_unchanged():
def test_staff_direct_edit_changes_the_number_without_request():
def test_staff_approval_updates_player_and_request():
def test_staff_rejection_keeps_old_number_and_records_note():
def test_duplicate_pending_request_is_rejected():
```

- [ ] **Step 2: Implement** — `PlayerlistUpdateForm`: for non-staff, if `pass_number`
  differs from the stored value, keep the stored value and create a pending request
  (the update page shows "Änderung beantragt: 12345 → 12346"); staff edits change
  `player.pass_number` directly. Staff inbox lists pending requests with old/new and
  approve/reject + note; approval updates `Player` and writes history + notification.

- [ ] **Step 3: Roster hint** — row shows a small "Passnummer-Änderung offen" marker.

- [ ] **Step 4: Verification and commit** — commit
  `feat(passcheck): staff-approved pass number changes`.

**Phase acceptance:** team user edits the number → request pending, roster still shows the
old number; staff approves → new number, history shows both; staff edits directly → no
request.

---

### Phase 10 — Import pipeline (interface only)

**Files:**
- Create: `passcheck/service/import_service.py`,
  `passcheck/templates/passcheck/player_import_preview.html`
- Modify: `passcheck/views.py`, `passcheck/urls.py`,
  `passcheck/templates/passcheck/roster_list.html`, `passcheck/forms.py`
- Tests: `passcheck/tests/test_import_service.py`, `passcheck/tests/test_import_view.py`
- Docs: `roster-management/overview.md` import section (states the adapter contract).

**Interfaces:**
- Consumes: `Playerlist`, `SidelineRole`, `RosterHistoryService`.
- Produces: `RosterImportAdapter`, `ImportCandidate`, `RosterImportService.preview/apply`,
  `NullImportAdapter`, URL `passcheck-player-import`
  (`team/<int:pk>/season/<int:season_id>/import/`).

- [ ] **Step 1: Failing tests with a fake adapter**

```python
def test_preview_marks_existing_pass_numbers_and_new_candidates():
def test_apply_creates_person_player_and_roster_row_with_history():
def test_apply_creates_sideline_entry_when_role_is_set():
def test_null_adapter_raises_import_not_configured():
def test_apply_is_idempotent_on_pass_number():
```

- [ ] **Step 2: Implement** — protocol + dataclass + service; dedupe by `pass_number` for
  players and by name/pass for sideline; apply creates `Person` → `Player` →
  `Playerlist` (same transaction) with `imported` history; does not use the buggy forms.

- [ ] **Step 3: View + template** — "Spieler importieren" button on the roster (staff and
  team user of the team); preview table with checkboxes (existing rows shown as "bereits
  vorhanden"); apply POST; when `NullImportAdapter` is wired, the page shows "Import noch
  nicht verfügbar" without an error.

- [ ] **Step 4: Verification and commit** — commit
  `feat(passcheck): roster import pipeline with swappable adapter`.

**Phase acceptance:** with the fake adapter in tests: preview shows 2 existing + 3 new;
apply imports 3 with history; the production wiring shows the friendly "not yet available"
message.

---

## 8. Review focus (uncovered inputs that will bite)

1. **Concurrent transfer approvals** — two staff approving the same pending transfer must
   not create two roster rows; use `select_for_update` in `approve` and re-check status.
2. **Missing `LeagueSeasonConfig`** — transfers/bans must still work with defaults (ban 1
   Spieltag, no email recipient recorded, deadline 31 May), never raise.
3. **Legacy rows without `season`** — the roster must show them under the year fallback and
   the carry-over must not silently drop them.
4. **Crafted POSTs against disabled form fields** — the transfer form's disabled fields and
   the update form's readonly pass number must be enforced server-side, not only in HTML.
5. **Jersey number collisions** — reactivation and carry-over must not violate
   `unique_team_jersey_number` (NULL jerseys are exempt; a carried-over number colliding
   with an already-created row must be reported, not crash).

---

## 9. Verification gates per phase

Run from the repo root unless stated otherwise:

```bash
pytest passcheck league_table gamedays -v          # affected shards
black .                                             # formatting
python3 scripts/check_scope_coverage.py             # scoped CI mapping
python3 scripts/check_app_boundaries.py --root .    # gamedays boundary
pip install import-linter==2.17 && lint-imports     # .importlinter layers
python3 scripts/check_branch_coverage.py --coverage coverage.json --base origin/master --shard <shard>
cd passcheck && npm run test:run && npm run eslint   # frontend phases 5/6
python3 scripts/check_frontend_branch_coverage.py --coverage passcheck/coverage/coverage-final.json --base origin/master --shard <shard>
```

Staging: deploy via `./container/deploy.sh stage`, then walk the phase acceptance script on
[stage.leaguesphere.app](https://stage.leaguesphere.app). No manual prod edits.

---

## 10. Delivery workflow

Per the repository roadmap convention (`2026-11-25-architecture-remediation-roadmap.md` §5):

1. Refine each phase into a work order if it grows beyond this plan's detail.
2. Implement in a worktree as a `gh stack` of small PRs — **one layer per phase** (Phase 5
   and 6 may share a layer if the frontend work is trivial). Signed conventional commits
   (`git commit -s`), PRs ready for review, never drafts.
3. CI green: pytest, black, scope coverage, app boundaries, import-linter, branch coverage,
   frontend tests/eslint/gate where applicable; an equivalence report is not required
   (schema migrations are expected in Phases 1–4), but staging verification is.
4. The agent never merges; the user merges bottom-up. Completed plans move to
   `docs/topics/planning/history/`.

---

## 11. Out of scope (agreed)

- §57 tackle/flag discipline separation.
- §55 upward-play / Festspielen rules (existing `EligibilityRule`).
- Automatic §16 youth detection (staff override covers it in v1).
- Real SMTP delivery (interface + recorded notifications only).
- The concrete import backend connector (adapter + fake + friendly stub only).
- Transfer workflow for sideline people (add directly at the new team).
- Per-league staff scoping (staff remain instance-wide, as today).
- Season date ranges on `Season`.

---

## 12. Requirement traceability

| User requirement | Phase |
|---|---|
| Current roster per season (entity, not year) | 2 |
| Guided carry-over of the latest season roster, preselected, deselectable | 2 |
| Delete = mark left with date; return keeps statistics | 1 |
| Leave reasons ("Hat aufgehört zu spielen", "Hat das Team gewechselt", …) | 1 |
| Pass number editable only via staff approval; staff direct edit | 9 |
| Transfer confirmation text (Landesverband) | 3 |
| Transfer bug (new player instead of transfer) fixed; no statistics loss | 1 + 3 |
| On-the-fly Wechselsperre with configurable Spieltage + floor | 4 |
| Staff-editable ban with mandatory note and rule reference | 4 |
| Ban reason/note transparent to the receiving team | 4 |
| Forecast: first eligible gameday | 4 |
| Email info for staff on transfer; email on `LeagueSeasonConfig` | 3 (interface) |
| Staff sees home team, receiving team, start, notes | 3 |
| Every change historicized (staff + team user), field-level granularity | 1 (foundation) + all phases |
| Scorecard v2 statistics survive transfers | 3 (aggregate by player) |
| Staff manual bans with note (e.g. unsportsmanlike conduct) | 7 |
| Ban implications in passcheck | 5 |
| Clean up TransferServer/TransferRepository/repositories | 3 |
| Sidelinepässe (non-players) with managed role list | 6 |
| Sideline presence checked in passcheck | 6 |
| Import players from an external backend (interface now) | 10 |
