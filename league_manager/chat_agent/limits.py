"""Abuse limits for the chat endpoints, shared by every worker process.

Counts come from the database, not from the per-process LocMemCache, so the
limits hold across gunicorn workers and survive worker recycling. Anonymous
callers are keyed on their client address (hashed), not on the signed owner
cookie, because a caller can drop the cookie and get a fresh one at will. A
global anonymous budget backs the per-address limit up in case the proxy
chain hands every caller the same address.
"""

import hashlib
import hmac
from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from league_manager.chat_agent.models import ChatConversation, ChatMessage

RATE_WINDOW = timedelta(minutes=15)
MESSAGE_LIMIT_PER_WINDOW = 30
CONVERSATION_LIMIT_PER_WINDOW = 10
ANONYMOUS_MESSAGE_BUDGET_PER_WINDOW = 300
# Traefik sets X-Forwarded-For to the caller, nginx appends Traefik's address:
# the caller is the second entry from the right.
TRUSTED_PROXY_DEPTH = 2


def _setting(name, default):
    return getattr(settings, name, default)


def client_address(request):
    """The caller's address as seen by the trusted proxy chain."""
    depth = _setting("CHAT_TRUSTED_PROXY_DEPTH", TRUSTED_PROXY_DEPTH)
    forwarded = [
        part.strip()
        for part in request.META.get("HTTP_X_FORWARDED_FOR", "").split(",")
        if part.strip()
    ]
    if depth > 0 and len(forwarded) >= depth:
        return forwarded[-depth]
    return request.META.get("REMOTE_ADDR", "")


def client_key(request):
    """A keyed hash of the caller's address: limits without storing the IP."""
    address = client_address(request)
    if not address:
        return ""
    digest = hmac.new(
        settings.SECRET_KEY.encode("utf-8"), address.encode("utf-8"), hashlib.sha256
    )
    return digest.hexdigest()[:64]


def _since():
    return timezone.now() - RATE_WINDOW


def _owner_filter(prefix, user, key):
    if user is not None:
        return {prefix + "owner": user}
    return {prefix + "owner__isnull": True, prefix + "client_key": key}


def conversation_limited(user, key):
    """Too many new conversations from this user or address in the window."""
    limit = _setting("CHAT_CONVERSATION_LIMIT", CONVERSATION_LIMIT_PER_WINDOW)
    recent = ChatConversation.objects.filter(
        created_at__gte=_since(), **_owner_filter("", user, key)
    )
    return recent.count() >= limit


def message_limited(user, key):
    """Too many messages from this user or address, or from all anonymous users."""
    since = _since()
    limit = _setting("CHAT_MESSAGE_LIMIT", MESSAGE_LIMIT_PER_WINDOW)
    messages = ChatMessage.objects.filter(role="user", created_at__gte=since)
    if messages.filter(**_owner_filter("conversation__", user, key)).count() >= limit:
        return True
    if user is not None:
        return False
    budget = _setting("CHAT_ANONYMOUS_BUDGET", ANONYMOUS_MESSAGE_BUDGET_PER_WINDOW)
    return messages.filter(conversation__owner__isnull=True).count() >= budget
