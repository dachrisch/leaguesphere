"""``Invitation``: a one-time link that turns into a grant on accept (R4-2, D20).

A league, club or team admin invites a person by e-mail to a preset or a single
action in a scope. The link carries a random token; only its SHA-256 is stored,
so the link is shown to the inviting admin once (and again only by
regenerating it, which invalidates the old one). It expires after 14 days and
is used once. An open invitation grants nothing: the grant is made on accept,
by ``Grant.objects.grant(..., by=<the inviter>)``, so the delegation rule (R66)
is checked again then.
"""

import hashlib
import secrets
from datetime import timedelta

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone

from access import actions as catalogue
from access.models.grant import scope_constraints

VALID_FOR = timedelta(days=14)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class InvitationQuerySet(models.QuerySet):
    def pending(self):
        """Neither accepted, withdrawn nor expired."""
        return self.filter(
            accepted_at__isnull=True,
            withdrawn_at__isnull=True,
            expires_at__gt=timezone.now(),
        )

    def by_token(self, token: str):
        """The invitation this token opens, if any (whatever its state)."""
        return self.filter(token_hash=hash_token(token or "")).first()


class Invitation(models.Model):
    email = models.EmailField()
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
    token_hash = models.CharField(max_length=64, unique=True, editable=False)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    accepted_at = models.DateTimeField(null=True, blank=True)
    accepted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    withdrawn_at = models.DateTimeField(null=True, blank=True)

    objects = InvitationQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at", "-pk"]
        indexes = [models.Index(fields=["scope_key", "-created_at"])]
        constraints = scope_constraints("invitation")

    def save(self, *args, **kwargs):
        self.scope_key = catalogue.scope_key_of(
            self.league_id, self.team_id, self.club_id, self.association_id
        )
        super().save(*args, **kwargs)

    def new_token(self) -> str:
        """Set a fresh token and expiry (the old link stops working); return the
        token, which is never stored. The caller saves."""
        token = secrets.token_urlsafe(32)
        self.token_hash = hash_token(token)
        self.expires_at = timezone.now() + VALID_FOR
        return token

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
        return (
            self.accepted_at is None
            and self.withdrawn_at is None
            and self.expires_at > timezone.now()
        )

    def __str__(self):
        return f"{self.email}: {self.preset or self.action} @ {self.scope_key}"
