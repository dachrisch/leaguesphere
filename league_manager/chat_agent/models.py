from django.conf import settings
from django.db import models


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
