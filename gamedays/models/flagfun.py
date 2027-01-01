"""Flag & Fun tournament registration models (#3134).

Kept out of ``gamedays.models`` to respect the source size budget; the package
re-exports every class. Rules live in ``gamedays.service.flagfun_service`` and
analytics capture in ``gamedays.service.flagfun_events``.
"""

from django.conf import settings
from django.db import models
from django.db.models import F, Q, QuerySet


class FlagFunRegistrationQuerySet(models.QuerySet):
    def active(self):
        return self.filter(withdrawn_at__isnull=True)


class FlagFunRegistrationManager(
    models.Manager.from_queryset(FlagFunRegistrationQuerySet)
):
    pass


class FlagFunRegistration(models.Model):
    """One team's registration for a Flag & Fun tournament.

    The association is stored at creation (derived from the team, or chosen
    when the team has none) so later team moves do not re-home a registration.
    Withdrawal is a soft delete: the row stays for the association's records,
    but active reads and name suggestions ignore it.
    """

    team = models.ForeignKey(
        "gamedays.Team",
        on_delete=models.PROTECT,
        related_name="flagfun_registrations",
    )
    association = models.ForeignKey(
        "gamedays.Association",
        on_delete=models.PROTECT,
        related_name="flagfun_registrations",
    )
    tournament_name = models.CharField(max_length=200)
    date_from = models.DateField()
    date_to = models.DateField(null=True, blank=True)
    comment = models.TextField(blank=True, default="")
    is_international = models.BooleanField(default=False)
    contact_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    contact_name = models.CharField(max_length=255, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="flagfun_registrations_created",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    withdrawn_at = models.DateTimeField(null=True, blank=True)
    withdrawn_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )

    objects = FlagFunRegistrationManager()

    class Meta:
        app_label = "gamedays"
        ordering = ["-date_from", "-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(date_to__isnull=True) | Q(date_to__gte=F("date_from")),
                name="flagfun_registration_date_range",
            ),
        ]
        indexes = [
            models.Index(
                fields=["team", "withdrawn_at"],
                name="flagfun_reg_team_withdrawn",
            ),
            models.Index(
                fields=["association", "withdrawn_at"],
                name="flagfun_reg_assoc_withdrawn",
            ),
            models.Index(
                fields=["created_at"],
                name="flagfun_reg_created_at",
            ),
        ]

    @property
    def is_active(self) -> bool:
        return self.withdrawn_at is None

    @property
    def is_withdrawn(self) -> bool:
        return self.withdrawn_at is not None

    def __str__(self):
        return f"{self.team_id}: {self.tournament_name} ({self.date_from})"


class FlagFunRegistrationTeam(models.Model):
    """An additional team on a registration: known ``Team`` or free text."""

    registration = models.ForeignKey(
        FlagFunRegistration,
        on_delete=models.CASCADE,
        related_name="additional_teams",
    )
    team = models.ForeignKey(
        "gamedays.Team",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    name = models.CharField(max_length=255, blank=True, default="")

    class Meta:
        app_label = "gamedays"
        ordering = ["pk"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    (Q(team__isnull=False) & Q(name=""))
                    | (Q(team__isnull=True) & ~Q(name=""))
                ),
                name="flagfun_addlteam_team_xor_name",
            ),
        ]

    def __str__(self):
        return f"{self.registration_id}: {self.team_id or self.name}"


class FlagFunRegistrationReferee(models.Model):
    """An additional referee: known official id (no cross-app FK) or name."""

    registration = models.ForeignKey(
        FlagFunRegistration,
        on_delete=models.CASCADE,
        related_name="additional_referees",
    )
    official_id = models.PositiveIntegerField(null=True, blank=True)
    name = models.CharField(max_length=255, blank=True, default="")

    class Meta:
        app_label = "gamedays"
        ordering = ["pk"]
        constraints = [
            models.CheckConstraint(
                condition=Q(official_id__isnull=False) | ~Q(name=""),
                name="flagfun_addlreferee_identity",
            ),
        ]

    def __str__(self):
        return f"{self.registration_id}: {self.official_id or self.name}"


class FlagFunEvent(models.Model):
    """Append-only analytics row for registration actions.

    Deliberately carries no registration FK and never stores names, comments
    or tokens: events survive row deletion and remain privacy-safe.
    """

    ACTION_CREATED = "created"
    ACTION_EDITED = "edited"
    ACTION_WITHDRAWN = "withdrawn"
    ACTION_CHOICES = [
        (ACTION_CREATED, "Created"),
        (ACTION_EDITED, "Edited"),
        (ACTION_WITHDRAWN, "Withdrawn"),
    ]

    OUTCOME_SUCCESS = "success"
    OUTCOME_BLOCKED = "blocked"
    OUTCOME_CHOICES = [
        (OUTCOME_SUCCESS, "Success"),
        (OUTCOME_BLOCKED, "Blocked"),
    ]

    actor_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    action = models.CharField(max_length=20, choices=ACTION_CHOICES)
    outcome = models.CharField(
        max_length=10, choices=OUTCOME_CHOICES, default=OUTCOME_SUCCESS
    )
    reason = models.CharField(max_length=40, blank=True, default="")
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        app_label = "gamedays"
        ordering = ["-created_at", "-pk"]
        indexes = [
            models.Index(fields=["created_at"], name="flagfun_event_created_at"),
            models.Index(
                fields=["action", "created_at"],
                name="flagfun_event_action_created",
            ),
        ]

    def __str__(self):
        return f"{self.action}/{self.outcome} ({self.created_at})"
