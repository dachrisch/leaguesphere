"""The roster domain's own tables.

These mirror passcheck's roster models field for field (plus the season,
leave-reason and history columns the roster management feature introduced) and
become the system of record at the alpha cutover. Passcheck keeps its own,
frozen copies of the same tables until Phase C drops them; the two never share
a table, so a copy can be re-run or reversed without touching passcheck.

Two consequences of living next to the frozen copies:

- Every foreign key that points at a *shared* model (``Team``, ``Season``,
  ``Gameday``, ``Person``, ``User``) names its reverse accessor ``roster_*``;
  the default names (``team.playerlist_set`` …) would clash with passcheck's
  and Django refuses to start (``fields.E304``).
- ``unique_team_jersey_number`` is conditional, and MySQL/MariaDB does not
  support partial unique indexes: like passcheck's, it is declared here (so
  SQLite and Postgres enforce it) and skipped with ``models.W036`` on our
  database. The uniqueness of an active jersey is enforced by the view/forms,
  not by a constraint, today.
"""

from datetime import date

from django.contrib.auth.models import User
from django.core.validators import integer_validator
from django.db import models
from django.db.models import Q, QuerySet
from django.utils.translation import gettext_lazy as _

from gamedays.models import Gameday, Person, Season, Team
from gamedays.service.roster_visibility import visible_team_ids

LEFT_REASON_CHOICES = [
    ("retired", "Hat aufgehört zu spielen"),
    ("team_change", "Hat das Team gewechselt"),
    ("other", "Sonstiges"),
]

HISTORY_ACTIONS = [
    ("created", "Angelegt"),
    ("updated", "Bearbeitet"),
    ("left", "Ausgetreten"),
    ("reactivated", "Zurückgekehrt"),
    ("transfer_release_confirmed", "Transfer initialisiert"),
    ("transfer_accepted", "Transfer angenommen"),
    ("transfer_rejected", "Transfer abgelehnt"),
    ("transferred", "Transferiert"),
    ("pass_number_requested", "Passnummer beantragt"),
    ("pass_number_approved", "Passnummer genehmigt"),
    ("pass_number_rejected", "Passnummer abgelehnt"),
    ("jersey_number_requested", "Trikotnummer beantragt"),
    ("jersey_number_approved", "Trikotnummer genehmigt"),
    ("jersey_number_rejected", "Trikotnummer abgelehnt"),
    ("markers_requested", "Kennzeichnungen beantragt"),
    ("markers_approved", "Kennzeichnungen genehmigt"),
    ("markers_rejected", "Kennzeichnungen abgelehnt"),
    ("ban_set", "Sperre verhängt"),
    ("ban_overridden", "Sperre angepasst"),
    ("ban_lifted", "Sperre aufgehoben"),
    ("imported", "Importiert"),
    ("season_carried_over", "Saison übernommen"),
]


class PlayerQuerySet(models.QuerySet):
    def visible_to(self, actor):
        """The players on a visible team's roster (R5-2)."""
        ids = visible_team_ids(actor)
        if ids is None:
            return self
        return self.filter(roster_entries__team_id__in=ids).distinct()


class Player(models.Model):
    person = models.ForeignKey(
        Person, on_delete=models.CASCADE, related_name="roster_players"
    )
    pass_number = models.CharField(max_length=20, validators=[integer_validator])
    foreigner_marker = models.BooleanField(
        default=False,
        help_text=_(
            "A-Kennzeichnung auf dem Spielberichtsbogen (§68, §98; Ausnahmen nach "
            "§68 Nr. 3 und 4 werden durch Nichtsetzen abgebildet)."
        ),
    )
    has_youth_pass = models.BooleanField(
        default=False,
        help_text=_(
            "Jugendpass-Kennzeichnung für ein Erwachsenenteam (§16, §98); wird nicht "
            "aus dem Geburtsjahr abgeleitet."
        ),
    )

    objects: QuerySet = PlayerQuerySet.as_manager()

    class Meta:
        verbose_name = _("Spieler")
        verbose_name_plural = _("Spieler")


class PlayerlistQuerySet(models.QuerySet):
    def visible_to(self, actor):
        """The roster rows of a visible team (R5-2)."""
        ids = visible_team_ids(actor)
        return self if ids is None else self.filter(team_id__in=ids)


class SidelineRole(models.Model):
    """A non-playing squad role (Trainer, Physio, ...): one global vocabulary.

    A ``Playerlist`` row with a sideline role is a *sideline entry*: it needs no
    jersey, it never counts toward player strength or eligibility, and it is
    present on a gameday through ``SidelinePresence`` instead of participation.
    """

    name = models.CharField(max_length=50, unique=True)
    sort_order = models.IntegerField(default=0)

    class Meta:
        ordering = ["sort_order", "name"]

    def __str__(self):
        return self.name


class Playerlist(models.Model):
    team = models.ForeignKey(
        Team, on_delete=models.DO_NOTHING, related_name="roster_entries"
    )
    player = models.ForeignKey(
        Player, on_delete=models.CASCADE, related_name="roster_entries"
    )
    jersey_number = models.IntegerField(null=True)
    # Set on a sideline entry (Trainer, Physio, ...) instead of a jersey.
    sideline_role = models.ForeignKey(
        SidelineRole,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="roster_entries",
    )
    joined_on = models.DateField(default=date.today)
    left_on = models.DateField(null=True, blank=True, default=None)
    left_reason = models.CharField(
        max_length=20, blank=True, default="", choices=LEFT_REASON_CHOICES
    )
    # The roster belongs to a season. Nullable forever: rows that predate the
    # season would otherwise need a guessed year.
    season = models.ForeignKey(
        Season,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="roster_entries",
    )
    gamedays = models.ManyToManyField(
        Gameday, through="PlayerlistGameday", related_name="roster_entries"
    )

    objects: QuerySet = PlayerlistQuerySet.as_manager()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["team", "jersey_number"],
                name="roster_unique_team_jersey_number",
                condition=models.Q(left_on=None) & ~models.Q(jersey_number=None),
            ),
            models.CheckConstraint(
                condition=Q(jersey_number__gte=0) & Q(jersey_number__lte=99),
                name="roster_jersey_number_btw_0_and_99",
            ),
            models.CheckConstraint(
                condition=Q(sideline_role__isnull=True) | Q(jersey_number__isnull=True),
                name="roster_sideline_entry_has_no_jersey",
            ),
        ]

    def __str__(self):
        return (
            f"{self.team.description}: {self.player.person.first_name} "
            f"{self.player.person.last_name} ({self.player.pass_number}) #{self.jersey_number}"
        )


class PlayerlistGameday(models.Model):
    playerlist = models.ForeignKey(
        Playerlist, on_delete=models.CASCADE, related_name="roster_participations"
    )
    gameday = models.ForeignKey(
        Gameday, on_delete=models.CASCADE, related_name="roster_participations"
    )
    gameday_jersey = models.IntegerField()

    class Meta:
        db_table = "roster_playerlist_gamedays"
        constraints = [
            models.CheckConstraint(
                condition=Q(gameday_jersey__gte=0) & Q(gameday_jersey__lte=99),
                name="roster_gameday_jersey_number_btw_0_and_99",
            ),
        ]

    objects: QuerySet = models.Manager()


class SidelinePresence(models.Model):
    """Whether one sideline entry is present on one gameday.

    Written by passcheck's roster PUT (through ``core.roster_port``), replaced
    as a whole on every PUT. A row exists for a submitted entry with its
    ``present`` flag; an entry without a row was never answered and reads as
    absent.
    """

    playerlist = models.ForeignKey(
        Playerlist, on_delete=models.CASCADE, related_name="sideline_presences"
    )
    gameday = models.ForeignKey(
        Gameday,
        on_delete=models.CASCADE,
        related_name="roster_sideline_presences",
    )
    present = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["playerlist", "gameday"],
                name="roster_unique_sideline_presence",
            ),
        ]

    objects: QuerySet = models.Manager()


class PlayerlistTransferQuerySet(models.QuerySet):
    def visible_to(self, actor):
        """A transfer from either side (D26): the giving and receiving team."""
        ids = visible_team_ids(actor)
        if ids is None:
            return self
        return self.filter(
            Q(current_team__team_id__in=ids) | Q(new_team_id__in=ids)
        ).distinct()


class PlayerlistTransfer(models.Model):
    """One transfer request, two-sided (D26; completion Liga-only since 2026-12-16).

    ``status`` stays ``pending`` from the release until the Liga decides: the
    sending team's release is the ``team_confirmed_at`` stamp, not a state.
    ``status="approved"`` means the player moved after the Liga approved it
    (``approved_by``/``approval_date`` set). ``accepted_by``/``accepted_at``/
    ``acceptance_note`` are legacy fields from the removed receiving-manager
    acceptance path; old rows may still carry them. ``status="rejected"``
    records the decider in ``approved_by`` and the reason in ``note``.
    """

    TRANSFER_STATUS = (
        ("pending", "Pending"),
        ("approved", "Approved"),
        ("rejected", "Rejected"),
    )
    created_at = models.DateTimeField(auto_now_add=True)
    current_team = models.ForeignKey(
        Playerlist, on_delete=models.CASCADE, related_name="roster_transfers"
    )
    new_team = models.ForeignKey(
        Team, on_delete=models.CASCADE, related_name="roster_incoming_transfers"
    )
    season = models.ForeignKey(
        Season,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="roster_transfers",
    )
    approved_by = models.ForeignKey(
        User,
        on_delete=models.DO_NOTHING,
        null=True,
        blank=True,
        default=None,
        related_name="roster_approved_transfers",
    )
    approval_date = models.DateTimeField(default=None, null=True, blank=True)
    status = models.CharField(max_length=20, choices=TRANSFER_STATUS, default="pending")
    note = models.TextField(default=None, blank=True, null=True)
    # Sending side (release).
    initiated_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        default=None,
        related_name="roster_initiated_transfers",
    )
    team_confirmed_at = models.DateTimeField(null=True, blank=True, default=None)
    release_note = models.TextField(blank=True, default="")
    # Receiving side (acceptance, D26).
    accepted_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        default=None,
        related_name="roster_accepted_transfers",
    )
    accepted_at = models.DateTimeField(null=True, blank=True, default=None)
    acceptance_note = models.TextField(blank=True, default="")
    hardship_note = models.TextField(blank=True, default="")

    objects: QuerySet = PlayerlistTransferQuerySet.as_manager()

    def __str__(self):
        return f"{self.current_team} -> {self.new_team} ({self.status})"


class PlayerBan(models.Model):
    """One ban of one player: a transfer ban (§60a) or a disciplinary one (§147).

    The transfer ban is computed on the fly from the receiving team's schedule
    and the league config (``TransferBanService.quote``); this row is the link
    that keeps the ban with the transfer, carries a staff override
    (``end_date`` + ``note``) and records the lift. ``end_date`` empty means
    "derived from the schedule".
    """

    BAN_TYPES = [("transfer", "Wechselsperre"), ("disciplinary", "Sperre")]
    player = models.ForeignKey("Player", on_delete=models.CASCADE, related_name="bans")
    ban_type = models.CharField(max_length=20, choices=BAN_TYPES)
    transfer = models.ForeignKey(
        PlayerlistTransfer,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="bans",
    )
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    note = models.TextField(blank=True, default="")
    rule_reference = models.CharField(max_length=255, blank=True, default="")
    created_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        related_name="roster_created_bans",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    lifted_at = models.DateTimeField(null=True, blank=True)

    objects: QuerySet = models.Manager()

    def __str__(self):
        return f"{self.player} ({self.ban_type}, {self.start_date})"


class NotificationRecord(models.Model):
    """A notification the system *would* send, recorded instead of sent.

    Email stays an interface: the recording backend is the only backend, so
    every notification is auditable and no SMTP client is imported.
    """

    STATUS_CHOICES = (
        ("recorded", "Recorded"),
        ("no_recipient", "No recipient"),
    )
    kind = models.CharField(max_length=40)
    recipient = models.EmailField(blank=True, default="")
    subject = models.CharField(max_length=255)
    body = models.TextField()
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="recorded")
    created_at = models.DateTimeField(auto_now_add=True)

    objects: QuerySet = models.Manager()

    def __str__(self):
        return f"{self.kind} -> {self.recipient or '-'} ({self.status})"


class PlayerHistoryEntry(models.Model):
    player = models.ForeignKey(Player, on_delete=models.CASCADE, related_name="history")
    playerlist = models.ForeignKey(
        Playerlist,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="history",
    )
    actor = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, related_name="roster_history"
    )
    action = models.CharField(max_length=40, choices=HISTORY_ACTIONS)
    changes = models.JSONField(default=dict)
    note = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    objects: QuerySet = models.Manager()

    class Meta:
        ordering = ["-created_at"]


class PassNumberChangeRequest(models.Model):
    """One team request to change a player's pass number or sheet markers.

    The team asks, the league decides: an approval writes the requested values
    onto ``Player`` (the pass number and markers belong to the player, not to
    one roster row). A Liga-Admin can still edit directly - that path creates
    no request at all. Only one request per player may be pending; the service
    enforces it (a conditional unique index is ignored on MariaDB).

    ``requested_number`` is empty for a marker-only request; the two marker
    fields are ``None`` when that marker was not part of the request.
    """

    STATUS_CHOICES = (
        ("pending", "Offen"),
        ("approved", "Genehmigt"),
        ("rejected", "Abgelehnt"),
    )
    player = models.ForeignKey(
        Player, on_delete=models.CASCADE, related_name="pass_number_requests"
    )
    playerlist = models.ForeignKey(
        Playerlist,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="change_requests",
    )
    requested_number = models.CharField(
        max_length=20, blank=True, default="", validators=[integer_validator]
    )
    requested_jersey_number = models.IntegerField(null=True, blank=True, default=None)
    requested_foreigner_marker = models.BooleanField(
        null=True, blank=True, default=None
    )
    requested_has_youth_pass = models.BooleanField(null=True, blank=True, default=None)
    note = models.TextField(blank=True, default="")
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="pending")
    requested_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        related_name="roster_pass_number_requests",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    decided_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="roster_decided_pass_number_requests",
    )
    decided_at = models.DateTimeField(null=True, blank=True)
    decision_note = models.TextField(blank=True, default="")

    objects: QuerySet = models.Manager()

    class Meta:
        ordering = ["-created_at"]

    @property
    def requests_markers(self) -> bool:
        return (
            self.requested_foreigner_marker is not None
            or self.requested_has_youth_pass is not None
        )

    def __str__(self):
        parts = []
        if self.requested_number:
            parts.append(f"Passnummer {self.requested_number}")
        if self.requested_jersey_number is not None:
            parts.append(f"Trikotnummer {self.requested_jersey_number}")
        if self.requested_foreigner_marker is not None:
            parts.append(f"A {self.requested_foreigner_marker}")
        if self.requested_has_youth_pass is not None:
            parts.append(f"J {self.requested_has_youth_pass}")
        return f"{self.player} -> {', '.join(parts) or 'Änderung'} ({self.status})"
