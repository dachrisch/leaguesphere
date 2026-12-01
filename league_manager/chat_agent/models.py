from django.conf import settings
from django.db import models


class ChatConversation(models.Model):
    """One chat session; the same OpenCode session is reused until it is closed."""

    class State(models.TextChoices):
        ACTIVE = "active", "Active"
        CLOSED = "closed", "Closed"

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="chat_agent_conversations",
    )
    anonymous_owner = models.CharField(max_length=64, blank=True)
    context_key = models.CharField(max_length=200, blank=True)
    session_id = models.CharField(max_length=255, blank=True)
    state = models.CharField(max_length=8, choices=State.choices, default=State.ACTIVE)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    closed_at = models.DateTimeField(null=True, blank=True)


class ChatJob(models.Model):
    class Stage(models.TextChoices):
        CLASSIFY = "classify", "Classify"
        HANDLE = "handle", "Handle"
        WORD = "word", "Word"
        DONE = "done", "Done"
        FAILED = "failed", "Failed"

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="chat_agent_jobs",
    )
    anonymous_owner = models.CharField(max_length=64, blank=True)
    conversation = models.ForeignKey(
        ChatConversation,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="jobs",
    )
    message = models.CharField(max_length=4000)
    stage = models.CharField(
        max_length=12, choices=Stage.choices, default=Stage.CLASSIFY
    )
    intent = models.CharField(max_length=32, blank=True)
    model_used = models.CharField(max_length=255, blank=True)
    tool_calls = models.JSONField(default=list)
    confirmation_state = models.CharField(max_length=16, default="none")
    response = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()


class ChatRun(models.Model):
    """Persisted record of a tool-side effect: what, why, when, who and result."""

    class State(models.TextChoices):
        DRAFT = "draft", "Draft"
        COMMITTED = "committed", "Committed"
        UNDONE = "undone", "Undone"
        FAILED = "failed", "Failed"

    job = models.ForeignKey(
        ChatJob, null=True, blank=True, on_delete=models.SET_NULL, related_name="runs"
    )
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="chat_agent_runs",
    )
    tool = models.CharField(max_length=64)
    action = models.CharField(max_length=32)
    scope = models.CharField(max_length=64, blank=True)
    reason = models.TextField(blank=True)
    payload = models.JSONField(default=dict)
    result = models.JSONField(default=dict)
    state = models.CharField(max_length=16, choices=State.choices, default=State.DRAFT)
    issue_number = models.CharField(max_length=32, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    undone_at = models.DateTimeField(null=True, blank=True)
