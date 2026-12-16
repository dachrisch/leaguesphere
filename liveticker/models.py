"""Fan-facing push data: subscriptions and the send outbox (F2).

Deliberately identity-free: a subscription is its endpoint, its encryption
keys, the notification switches and the followed teams -- no user, no IP, no
user agent, no player. The endpoint and keys are a device's capability, so
``__str__`` never prints them and no view logs them.

``PushOutbox`` is the transactional outbox between the game write and the
sender: the receiver writes one row in the game write's transaction, so a
milestone alert exists exactly when the write that caused it committed.
"""

import uuid

from django.db import models
from django.utils import timezone

from gameevents.service.vocabulary import TOUCHDOWN


class PushSubscription(models.Model):
    """One browser/device subscription (the Web Push endpoint and keys)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    endpoint = models.TextField(unique=True)
    p256dh = models.CharField(max_length=255)
    auth = models.CharField(max_length=255)
    notify_kickoff = models.BooleanField(default=True)
    notify_touchdown = models.BooleanField(default=True)
    notify_final = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        # Never the endpoint or the keys: they authorize sends to the device.
        return f"push subscription {self.pk}"


class PushSubscriptionTeam(models.Model):
    """A followed team of one subscription (unique per pair)."""

    subscription = models.ForeignKey(
        PushSubscription, on_delete=models.CASCADE, related_name="team_links"
    )
    team = models.ForeignKey("gamedays.Team", on_delete=models.CASCADE)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["subscription", "team"],
                name="unique_push_subscription_team",
            )
        ]


class PushOutbox(models.Model):
    """One pending fan notification, written in the game write's transaction."""

    KIND_KICKOFF = "kickoff"
    KIND_TOUCHDOWN = "touchdown"
    KIND_FINAL = "final"
    KIND_CHOICES = [
        (KIND_KICKOFF, "Kickoff"),
        (KIND_TOUCHDOWN, TOUCHDOWN),
        (KIND_FINAL, "Final"),
    ]

    STATUS_PENDING = "pending"
    STATUS_SENT = "sent"
    STATUS_DEAD = "dead"
    STATUS_CHOICES = [
        (STATUS_PENDING, "Pending"),
        (STATUS_SENT, "Sent"),
        (STATUS_DEAD, "Dead"),
    ]

    #: Stable natural key: ``game:<id>:kickoff|final`` or
    #: ``game:<id>:td:<teamlog sequence>``. The unique constraint is what makes
    #: retries, double signals and two concurrent writers enqueue once.
    dedupe_key = models.CharField(max_length=100, unique=True)
    kind = models.CharField(max_length=20, choices=KIND_CHOICES)
    game = models.ForeignKey(
        "gamedays.Gameinfo", null=True, blank=True, on_delete=models.CASCADE
    )
    gameday = models.ForeignKey(
        "gamedays.Gameday", null=True, blank=True, on_delete=models.CASCADE
    )
    #: Sequence of the touchdown row, empty for kickoff/final.
    ref = models.CharField(max_length=64, blank=True, default="")
    #: F5 notice content, rendered by the sender; ``None`` for game milestones.
    notice_payload = models.JSONField(null=True, blank=True)
    status = models.CharField(
        max_length=20, choices=STATUS_CHOICES, default=STATUS_PENDING
    )
    attempts = models.PositiveSmallIntegerField(default=0)
    available_at = models.DateTimeField(default=timezone.now)
    locked_at = models.DateTimeField(null=True, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    last_error = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(
                fields=["status", "available_at"],
                name="liveticker_outbox_pending_idx",
            )
        ]

    def __str__(self):
        return f"{self.dedupe_key} [{self.status}]"
