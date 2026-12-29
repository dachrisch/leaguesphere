from django.conf import settings
from django.db import models


class RoleAudit(models.Model):
    """One row per grant or revoke (written only by ``Grant.objects.grant/revoke``),
    or per team join link event (``LINK``, ``access.service.join``)."""

    GRANT = "grant"
    REVOKE = "revoke"
    # a team join link was created, used or revoked (R4-8); ``source`` says
    # which (``join_create``/``join_use``/``join_revoke``). Never a grant:
    # readers of grants and revokes filter on those two.
    LINK = "link"

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    subject = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    # "user:<id>", kept when the subject FK is nulled (a cascade from a deleted user)
    subject_label = models.CharField(max_length=40, blank=True, default="")
    preset_or_action = models.CharField(max_length=64)
    scope_key = models.CharField(max_length=32)
    # "grant" or "revoke" (the plan calls this column `action`; renamed so it
    # cannot be confused with a catalogue action).
    change = models.CharField(
        max_length=6, choices=[(GRANT, "grant"), (REVOKE, "revoke"), (LINK, "link")]
    )
    # Where a seeded grant came from (R2-4: its proposal source, e.g.
    # "gameday_author", "team_account"); empty for every other write. The
    # shadow report reads it to tell intended widenings from unintended ones.
    source = models.CharField(max_length=32, blank=True, default="")
    at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-at", "-pk"]
        indexes = [
            models.Index(fields=["subject", "-at"]),
            # the league audit view reads a league's and its teams' rows (R4-5)
            models.Index(fields=["scope_key", "-at"], name="access_roleaudit_scope_at"),
        ]

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise ValueError("RoleAudit rows are append-only")
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.change} {self.preset_or_action} {self.scope_key}"


class RolloutAudit(models.Model):
    """One row per rollout change, written by ``access.service.rollout``."""

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    scope_key = models.CharField(max_length=32)
    area = models.CharField(max_length=32)
    old_mode = models.CharField(max_length=6)
    new_mode = models.CharField(max_length=6)
    at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-at", "-pk"]

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise ValueError("RolloutAudit rows are append-only")
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.scope_key} {self.area}: {self.old_mode} -> {self.new_mode}"


class ImpersonationAudit(models.Model):
    """One row per "view as user" session (F5 feature #3476).

    Written by ``access.impersonation.start_impersonation``; ``ended_at`` is
    set by ``stop_impersonation`` (or stays NULL when the session expired
    without a stop). ``admin_label``/``target_label`` keep "user:<id>" after a
    deleted account. The actor column always names the real SYSTEM_ADMIN, never
    the impersonated user.
    """

    admin = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    admin_label = models.CharField(max_length=40)
    target = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    target_label = models.CharField(max_length=40)
    started_at = models.DateTimeField(auto_now_add=True)
    ended_at = models.DateTimeField(null=True, blank=True)
    ip = models.CharField(max_length=45, blank=True, default="")
    session_key = models.CharField(max_length=64, blank=True, default="")

    class Meta:
        ordering = ["-started_at", "-pk"]
        indexes = [
            models.Index(fields=["admin", "-started_at"]),
            models.Index(fields=["target", "-started_at"]),
        ]

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise ValueError("ImpersonationAudit rows are append-only")
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.admin_label} as {self.target_label}"


class AuditEvent(models.Model):
    """A write a ``SYSTEM_ADMIN`` made in a league whose area is *on* (D5, R48).

    Written only by ``access.audit.record_write`` (the ``core.authz.audit_write``
    hook), in the write's transaction. One row per league the object belongs
    to. Ids only: the object is ``Type:pk``, never its name. Kept 12 months
    (D24; the retention command comes with R4-5).
    """

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    # "user:<id>", kept when the actor FK is nulled (a deleted user)
    actor_label = models.CharField(max_length=40)
    action = models.CharField(max_length=64)
    scope_key = models.CharField(
        max_length=32
    )  # league:<id>, club:<id>, team:<id>, sys
    object_ref = models.CharField(max_length=80)  # Type:pk
    at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-at", "-pk"]
        indexes = [models.Index(fields=["scope_key", "-at"])]

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise ValueError("AuditEvent rows are append-only")
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.actor_label} {self.action} {self.object_ref} {self.scope_key}"
