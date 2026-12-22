"""Team rename history and leave/rename workflow models (#3266).

Kept out of the already-large ``gamedays.models`` module to respect the source
size budget; ``gamedays.models`` re-exports both classes.
"""

from django.contrib.auth.models import User
from django.db import models
from django.utils.translation import gettext_lazy as _


class TeamFormerNamesMixin:
    """Read-only former-name hint used by team views and templates (#3266)."""

    @property
    def former_names(self) -> list[str]:
        """Former full names, newest first (empty without prefetched history)."""
        from gamedays.service.team_name_history import former_names_for

        return former_names_for(self)


class TeamNameHistory(models.Model):
    """A former name of a team with its validity window (#3266).

    ``valid_from`` is inclusive and ``valid_until`` is exclusive: a rename with
    effective date D closes the old name at D (``valid_until=D``) and the
    current ``Team`` fields apply from D onward. The first row may have a NULL
    ``valid_from`` (the name predates recorded history). Existing teams without
    rows fall back to their current fields for every date.
    """

    team = models.ForeignKey(
        "gamedays.Team", on_delete=models.CASCADE, related_name="name_history"
    )
    description = models.CharField(max_length=255)
    name = models.CharField(max_length=100, blank=True, default="")
    display_name = models.CharField(max_length=255, blank=True, default="")
    valid_from = models.DateField(null=True, blank=True)
    valid_until = models.DateField()
    changed_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True
    )
    reason = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = "gamedays"
        ordering = ["valid_until", "pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["team", "valid_until"],
                name="gamedays_team_name_history_unique_until",
            )
        ]
        indexes = [
            models.Index(fields=["team", "valid_from", "valid_until"]),
        ]

    def __str__(self):
        return f"{self.team_id}: {self.description} ({self.valid_from}..{self.valid_until})"

    def clean(self):
        super().clean()
        from gamedays.service.team_name_history import validate_name_history_row

        validate_name_history_row(self)


class TeamLeaveRenameRequest(models.Model):
    """Pending/decided team leave-club + rename request (#3266).

    Created by a club manager of the team's club or a Liga-Admin and decided by
    a Liga-Admin (``team.manage`` at league scope). Approval applies the change
    to the existing ``Team`` row in place and audits through
    ``ClubHistoryService`` / ``TeamNameHistory``; no parallel audit log exists.
    """

    STATUS_PENDING = "pending"
    STATUS_APPROVED = "approved"
    STATUS_REJECTED = "rejected"
    STATUS_CHOICES = [
        (STATUS_PENDING, _("gamedays.models.team_leave_rename_status_pending")),
        (STATUS_APPROVED, _("gamedays.models.team_leave_rename_status_approved")),
        (STATUS_REJECTED, _("gamedays.models.team_leave_rename_status_rejected")),
    ]

    team = models.ForeignKey(
        "gamedays.Team", on_delete=models.CASCADE, related_name="leave_rename_requests"
    )
    source_club = models.ForeignKey(
        "gamedays.Club",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    destination_club = models.ForeignKey(
        "gamedays.Club",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    new_club_data = models.JSONField(default=dict, blank=True)
    new_name = models.CharField(max_length=100, blank=True, default="")
    new_description = models.CharField(max_length=255, blank=True, default="")
    new_display_name = models.CharField(max_length=255, blank=True, default="")
    reason = models.TextField()
    effective_date = models.DateField()
    status = models.CharField(
        max_length=20, choices=STATUS_CHOICES, default=STATUS_PENDING
    )
    requested_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, related_name="+"
    )
    requested_at = models.DateTimeField(auto_now_add=True)
    decided_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    decided_at = models.DateTimeField(null=True, blank=True)
    decision_note = models.TextField(blank=True, default="")
    moodle_sync_results = models.JSONField(default=list, blank=True)

    class Meta:
        app_label = "gamedays"
        ordering = ["-requested_at", "-pk"]
        indexes = [
            models.Index(fields=["team", "status"]),
        ]

    def __str__(self):
        return f"{self.team_id}: {self.status} {self.effective_date}"

    @property
    def destination_label(self):
        if self.destination_club_id:
            return self.destination_club.name
        return (self.new_club_data or {}).get("name", "")

    @property
    def is_new_club(self):
        return bool(self.new_club_data)
