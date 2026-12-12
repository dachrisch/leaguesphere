"""``JoinLink``: a reusable team link that files access requests (R4-8; R74, D45).

A team's manager or an admin of its league creates one for people who have no
account yet, typically scorekeepers on a gameday morning: valid 48 hours by
default and at most 7 days, at most 30 uses, revocable. Using it creates an
account with the person's own password (or uses the signed-in one) and files
an ``AccessRequest`` for the team, ``SCOREKEEPER`` unless the person picks
another preset the creator could grant. It grants nothing by itself.

Only the token's SHA-256 is stored (``access.models.invitation.hash_token``);
the link and its QR code are shown once, when created.
"""

import secrets
from datetime import timedelta

from django.conf import settings
from django.db import models
from django.utils import timezone

from access.models.invitation import hash_token

DEFAULT_VALID = timedelta(hours=48)
MAX_VALID = timedelta(days=7)
MAX_USES = 30


class JoinLinkQuerySet(models.QuerySet):
    def usable(self):
        """Not revoked, not expired, not used up."""
        return self.filter(
            revoked_at__isnull=True,
            expires_at__gt=timezone.now(),
            uses__lt=models.F("max_uses"),
        )

    def by_token(self, token: str):
        return (
            self.filter(token_hash=hash_token(token or ""))
            .select_related("team", "created_by")
            .first()
        )


class JoinLink(models.Model):
    team = models.ForeignKey("gamedays.Team", on_delete=models.CASCADE)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+"
    )
    token_hash = models.CharField(max_length=64, unique=True, editable=False)
    preset = models.CharField(max_length=32, default="SCOREKEEPER")
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    max_uses = models.PositiveSmallIntegerField(default=MAX_USES)
    uses = models.PositiveSmallIntegerField(default=0)
    revoked_at = models.DateTimeField(null=True, blank=True)

    objects = JoinLinkQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at", "-pk"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(max_uses__gte=1, max_uses__lte=MAX_USES),
                name="access_joinlink_max_uses",
            ),
        ]

    def new_token(self) -> str:
        """Set a fresh token; return it (never stored). The caller saves."""
        token = secrets.token_urlsafe(32)
        self.token_hash = hash_token(token)
        return token

    @property
    def scope_key(self) -> str:
        return f"team:{self.team_id}"

    @property
    def is_usable(self) -> bool:
        return (
            self.revoked_at is None
            and self.expires_at > timezone.now()
            and self.uses < self.max_uses
        )

    def __str__(self):
        return f"team:{self.team_id} {self.preset} ({self.uses}/{self.max_uses})"
