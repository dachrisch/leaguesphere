"""``DenialAudit``: a refusal the kernel decided (R4-5; R47, D24).

Written by ``access.audit.record_denial`` (the ``core.authz`` denial hook) for
a signed-in actor refused at a choke point whose area is *on*, with
``AUTHZ_CONTEXT`` on: the kernel's refusals, not the legacy rule's. Sampled:
at most one row per actor and route (the URL pattern, not the path) every
10 minutes, so a retry loop cannot
flood the table. Ids only. Kept 90 days (``purge_audit``).
"""

from django.conf import settings
from django.db import models


class DenialAudit(models.Model):
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    # "user:<id>" or "official:<id>", kept when the user goes
    actor_label = models.CharField(max_length=40)
    action = models.CharField(max_length=64)
    scope_key = models.CharField(max_length=32)  # league:<id>, team:<id> or sys
    # the URL pattern (api/gamedays/<int:pk>/edit/), never the path or query
    route = models.CharField(max_length=200)
    at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-at", "-pk"]
        indexes = [
            models.Index(fields=["actor_label", "route", "-at"]),
            models.Index(fields=["scope_key", "-at"]),
        ]

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise ValueError("DenialAudit rows are append-only")
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.actor_label} {self.action} {self.scope_key} {self.route}"
