"""In-app notifications, queued email deliveries and per-category email choices.

Notifications and deliveries are separate rows (D2): a notification always
belongs to a ``User``; a delivery only needs an address, so a league staff
mailbox without an account receives mail too. Rows are written by
``notifications.service.notify()`` inside the caller's transaction; nothing is
sent from a web request.
"""

from django.conf import settings
from django.db import models
from django.utils import timezone


class Notification(models.Model):
    """One in-app notification for one user."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notifications",
    )
    kind = models.CharField(max_length=64)
    params = models.JSONField(default=dict, blank=True)
    url = models.CharField(max_length=500, blank=True, default="")
    subject = models.CharField(max_length=200, blank=True, default="")
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-created_at", "-pk")
        indexes = [
            models.Index(fields=["user", "read_at"]),
            models.Index(fields=["user", "-created_at"]),
            models.Index(fields=["subject"]),
        ]

    def __str__(self):
        return f"{self.kind} -> {self.user_id}"

    @property
    def rendered_title(self):
        from notifications.rendering import render

        return render(self.kind, self.params).title

    @property
    def rendered_body(self):
        from notifications.rendering import render

        return render(self.kind, self.params).body


class EmailDelivery(models.Model):
    """One queued email to one address, sent by the notifications worker."""

    PENDING = "pending"
    SENT = "sent"
    FAILED = "failed"
    SKIPPED = "skipped"
    RECORDED = "recorded"
    STATUS_CHOICES = (
        (PENDING, "Pending"),
        (SENT, "Sent"),
        (FAILED, "Failed"),
        (SKIPPED, "Skipped"),
        (RECORDED, "Recorded"),
    )

    notification = models.ForeignKey(
        Notification,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="deliveries",
    )
    recipient_email = models.EmailField()
    kind = models.CharField(max_length=64)
    params = models.JSONField(default=dict, blank=True)
    url = models.CharField(max_length=500, blank=True, default="")
    subject = models.CharField(max_length=200, blank=True, default="")
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=PENDING)
    attempts = models.PositiveSmallIntegerField(default=0)
    available_at = models.DateTimeField(default=timezone.now)
    locked_at = models.DateTimeField(null=True, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    last_error = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("created_at", "pk")
        indexes = [models.Index(fields=["status", "available_at"])]

    def __str__(self):
        return f"{self.kind} -> {self.recipient_email} ({self.status})"


class EmailPreference(models.Model):
    """A user's explicit email choice for a category (D4).

    Only choices a user made are stored; without a row the kind's catalog
    default applies.
    """

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="email_preferences",
    )
    category = models.CharField(max_length=32)
    enabled = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "category"],
                name="notifications_emailpreference_user_category_uniq",
            )
        ]

    def __str__(self):
        return f"{self.user_id}: {self.category}={self.enabled}"
