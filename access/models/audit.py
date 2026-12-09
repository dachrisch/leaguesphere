from django.conf import settings
from django.db import models


class RoleAudit(models.Model):
    """One row per grant or revoke; written only by ``Grant.objects.grant/revoke``."""

    GRANT = "grant"
    REVOKE = "revoke"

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
        max_length=6, choices=[(GRANT, "grant"), (REVOKE, "revoke")]
    )
    at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-at", "-pk"]
        indexes = [models.Index(fields=["subject", "-at"])]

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
