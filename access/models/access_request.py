"""``AccessRequest``: a user asks for a right; an approver decides (R4-7; R70, D34, D44).

A request names a preset or a single action and a scope (``league:<id>``,
``club:<id>``, ``team:<id>`` or ``sys`` for a platform preset other than
``SYSTEM_ADMIN``),
a reason, and its state: ``open`` until the first approver decides
(``approved`` or ``denied``), the requester withdraws it, or 14 days pass
(``expired``). Approval is an ordinary ``Grant.objects.grant()`` by the approver
(``access.service.requests``), so R66 is checked again and ``RoleAudit``
records it.

The row is its own audit trail: who asked, when, for what and why, who decided
and when, with a note; ``decided_at`` also stamps a withdrawal or expiry.
Its state only moves forward from ``open``. An approval also writes the
grant's ``RoleAudit`` row.

One open request per requester, right and scope (R70): ``open_key`` holds
``<requester>:<grant_key>@<scope_key>`` while the request is open and NULL
afterwards; MariaDB allows any number of NULLs in a unique index, so the
constraint binds only the open ones.
"""

from datetime import timedelta

from django.conf import settings
from django.db import models
from django.utils import timezone

from access import actions as catalogue
from access.models.grant import scope_constraints

VALID_FOR = timedelta(days=14)


class AccessRequestQuerySet(models.QuerySet):
    def open(self):
        """Open and not yet past their expiry."""
        return self.filter(state=AccessRequest.OPEN, expires_at__gt=timezone.now())


class AccessRequest(models.Model):
    OPEN = "open"
    APPROVED = "approved"
    DENIED = "denied"
    EXPIRED = "expired"
    WITHDRAWN = "withdrawn"
    STATES = (OPEN, APPROVED, DENIED, EXPIRED, WITHDRAWN)

    requester = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+"
    )
    preset = models.CharField(max_length=32, null=True, blank=True)
    action = models.CharField(max_length=64, null=True, blank=True)
    league = models.ForeignKey(
        "gamedays.League", null=True, blank=True, on_delete=models.CASCADE
    )
    club = models.ForeignKey(
        "gamedays.Club", null=True, blank=True, on_delete=models.CASCADE
    )
    team = models.ForeignKey(
        "gamedays.Team", null=True, blank=True, on_delete=models.CASCADE
    )
    association = models.ForeignKey(
        "gamedays.Association", null=True, blank=True, on_delete=models.CASCADE
    )
    scope_key = models.CharField(max_length=32, editable=False)
    reason = models.TextField(max_length=500, blank=True)
    state = models.CharField(
        max_length=10, choices=[(s, s) for s in STATES], default=OPEN
    )
    open_key = models.CharField(
        max_length=160, null=True, blank=True, unique=True, editable=False
    )
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    decided_at = models.DateTimeField(null=True, blank=True)
    note = models.CharField(max_length=500, blank=True)

    objects = AccessRequestQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at", "-pk"]
        indexes = [
            models.Index(fields=["state", "scope_key"]),
            models.Index(fields=["requester", "-created_at"]),
        ]
        constraints = scope_constraints("accessrequest")

    @property
    def key(self) -> str:
        return self.preset or self.action

    @property
    def grant_key(self) -> str:
        return f"preset:{self.preset}" if self.preset else f"action:{self.action}"

    @property
    def scope(self):
        if self.club_id:
            return self.club
        if self.team_id:
            return self.team
        if self.association_id:
            return self.association
        return self.league

    @property
    def is_open(self) -> bool:
        return self.state == self.OPEN and self.expires_at > timezone.now()

    def save(self, *args, **kwargs):
        self.scope_key = catalogue.scope_key_of(
            self.league_id, self.team_id, self.club_id, self.association_id
        )
        if self.expires_at is None:
            self.expires_at = timezone.now() + VALID_FOR
        self.open_key = (
            f"{self.requester_id}:{self.grant_key}@{self.scope_key}"
            if self.state == self.OPEN
            else None
        )
        if kwargs.get("update_fields") is not None:
            kwargs["update_fields"] = set(kwargs["update_fields"]) | {"open_key"}
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.requester_id}: {self.key} @ {self.scope_key} ({self.state})"
