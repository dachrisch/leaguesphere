from datetime import timedelta

from django.conf import settings
from django.db import models
from django.utils import timezone


def timezone_now():
    return timezone.now()


def default_expires_at():
    return timezone.now() + timedelta(days=1)


class ChatConversation(models.Model):
    """One user-visible conversation; owns an optional OpenCode session."""

    class State(models.TextChoices):
        ACTIVE = "active", "Active"
        CLOSED = "closed", "Closed"

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="chat_conversations",
    )
    anonymous_owner = models.CharField(max_length=64, blank=True)
    # Keyed hash of the caller's address, for the anonymous abuse limits.
    client_key = models.CharField(max_length=64, blank=True, db_index=True)
    state = models.CharField(max_length=8, choices=State.choices, default=State.ACTIVE)
    context_key = models.CharField(max_length=64, blank=True)
    session_id = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    last_activity = models.DateTimeField(default=timezone_now)
    expires_at = models.DateTimeField()
    closed_at = models.DateTimeField(null=True, blank=True)


class ChatMessage(models.Model):
    """A durable ordered turn in a conversation."""

    conversation = models.ForeignKey(
        ChatConversation, on_delete=models.CASCADE, related_name="messages"
    )
    role = models.CharField(max_length=16)
    text = models.TextField()
    response = models.JSONField(default=dict)
    status = models.CharField(max_length=16, default="done")
    created_at = models.DateTimeField(auto_now_add=True)


class ChatJob(models.Model):
    """Background work for one message. Never stores the model session ID."""

    class State(models.TextChoices):
        QUEUED = "queued", "Queued"
        RUNNING = "running", "Running"
        DONE = "done", "Done"
        FAILED = "failed", "Failed"
        CANCELLED = "cancelled", "Cancelled"

    message = models.OneToOneField(
        ChatMessage, on_delete=models.CASCADE, related_name="job"
    )
    response_message = models.OneToOneField(
        ChatMessage,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="job_response",
    )
    state = models.CharField(max_length=10, choices=State.choices, default=State.QUEUED)
    attempts = models.PositiveIntegerField(default=0)
    error_code = models.CharField(max_length=64, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(default=default_expires_at)


class ChatRun(models.Model):
    """Audit record for a ticket draft, confirmation or undo."""

    class State(models.TextChoices):
        DRAFT = "draft", "Draft"
        CONFIRMING = "confirming", "Confirming"
        COMMITTED = "committed", "Committed"
        UNDOING = "undoing", "Undoing"
        UNDONE = "undone", "Undone"
        FAILED = "failed", "Failed"

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="chat_runs",
    )
    conversation = models.ForeignKey(
        ChatConversation,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="runs",
    )
    action = models.CharField(max_length=32)
    state = models.CharField(max_length=12, choices=State.choices, default=State.DRAFT)
    payload = models.JSONField(default=dict)
    payload_hash = models.CharField(max_length=64, blank=True)
    result = models.JSONField(default=dict)
    error_code = models.CharField(max_length=64, blank=True)
    issue_number = models.CharField(max_length=32, blank=True)
    issue_url = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    confirmed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="chat_run_confirmations",
    )
    undone_at = models.DateTimeField(null=True, blank=True)
    undone_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="chat_run_undos",
    )
    undo_reason = models.TextField(blank=True)


class ChatTicketSearch(models.Model):
    """One GitHub duplicate search, counted for the per-user hourly limit."""

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="chat_ticket_searches",
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
