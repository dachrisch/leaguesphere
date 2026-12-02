"""Delete chat data once its conversation has expired.

``expires_at`` only hides a conversation from the API. The user's free text
can carry personal data, so expired conversations, their messages and their
jobs are deleted after a short grace period instead of being kept forever.
"""

from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from league_manager.chat_agent.models import ChatConversation

RETENTION_GRACE = timedelta(hours=24)


def expired_conversations(now=None):
    grace = getattr(settings, "CHAT_RETENTION_GRACE", RETENTION_GRACE)
    cutoff = (now or timezone.now()) - grace
    return ChatConversation.objects.filter(expires_at__lt=cutoff)


def purge_expired(now=None):
    """Delete expired conversations; messages and jobs cascade. Returns a count."""
    deleted, _per_model = expired_conversations(now).delete()
    return deleted
