"""Delete chat data once its conversation has expired.

``expires_at`` only hides a conversation from the API. The user's free text
can carry personal data, so expired conversations, their messages and their
jobs are deleted after a short grace period instead of being kept forever.
"""

from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from league_manager.chat_agent import opencode_client
from league_manager.chat_agent.models import ChatConversation, ChatTicketSearch

RETENTION_GRACE = timedelta(hours=24)


def expired_conversations(now=None):
    grace = getattr(settings, "CHAT_RETENTION_GRACE", RETENTION_GRACE)
    cutoff = (now or timezone.now()) - grace
    return ChatConversation.objects.filter(expires_at__lt=cutoff)


def purge_expired(now=None):
    """Delete expired conversations; messages and jobs cascade. Returns a count.

    Their opencode sessions are deleted on the server first, so no session
    outlives the conversation that owns it.
    """
    expired = expired_conversations(now)
    if opencode_client.configured():
        for session_id in expired.exclude(session_id="").values_list(
            "session_id", flat=True
        ):
            opencode_client.delete_session(session_id)
    deleted, _per_model = expired.delete()
    searches, _per_model = ChatTicketSearch.objects.filter(
        created_at__lt=(now or timezone.now()) - RETENTION_GRACE
    ).delete()
    deleted += searches
    return deleted
