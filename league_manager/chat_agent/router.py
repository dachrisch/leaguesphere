import re

from django.conf import settings
from django.core import signing
from django.core.cache import cache
from django.urls import reverse

from league_manager.chat_agent.help_tools import search_help_topics
from league_manager.help.registry import get_topic, localized

MAX_MESSAGE_LENGTH = 4000
OWNER_COOKIE = "chat_agent_owner"
DRAFT_COOKIE = "chat_agent_draft"
COOKIE_MAX_AGE = 15 * 60


APP_DATA_PATTERNS = (
    re.compile(
        r"\b(my|our|mein|meine|unsere?)\b.*\b(team|score|spiel|ergebnis|gameday|spieltag)\b",
        re.I,
    ),
    re.compile(
        r"\b(score|ergebnis|stand)\b.*\b(yesterday|today|gestern|heute|spiel|team)\b",
        re.I,
    ),
    re.compile(r"\b(games?|spiele?|results?|ergebnisse?)\b.*\b(today|heute)\b", re.I),
)
BUG_PATTERN = re.compile(
    r"\b(bug|feature|fehler|funktion|verbesserung|problem)\b", re.I
)


def _sign_in_result(intent):
    return {
        "intent": intent,
        "action": "sign_in",
        "reply": "Bitte melde dich an, um fortzufahren.",
        "login_url": f"{reverse('login')}?next={reverse('help-index')}",
        "topic_slug": None,
        "suggestions": [],
    }


def route_message(message):
    """Route without exposing private app data or staff-only help content."""
    normalized = " ".join(message.lower().split())
    if any(pattern.search(normalized) for pattern in APP_DATA_PATTERNS):
        return _sign_in_result("app_data")
    if BUG_PATTERN.search(normalized):
        return _sign_in_result("bug_or_feature")

    if any(
        keyword in normalized
        for keyword in (
            "record results",
            "enter results",
            "ergebnisse",
            "spielstand",
            "resultat",
        )
    ):
        topic = get_topic("ergebnisse-erfassen")
        title = localized(topic.title, "de")
        suggestion = {
            "slug": topic.slug,
            "title": title,
            "summary": localized(topic.summary, "de"),
            "url": f"/help/{topic.slug}/",
        }
        return {
            "intent": "help",
            "action": "fast_path",
            "reply": f"Hier findest du die Anleitung: {title}",
            "login_url": None,
            "topic_slug": topic.slug,
            "suggestions": [suggestion],
        }

    topics = search_help_topics(message)
    return {
        "intent": "help",
        "action": "suggestions",
        "reply": "Hier sind passende Hilfethemen:",
        "login_url": None,
        "topic_slug": None,
        "suggestions": topics[:3],
    }


def allow_anonymous_request(request):
    """Limit anonymous traffic to 20 chat requests per IP per 15 minutes."""
    address = request.META.get("REMOTE_ADDR", "unknown")
    key = f"chat-agent:anon:{address}"
    count = cache.get(key, 0)
    if count >= 20:
        return False
    cache.set(key, count + 1, timeout=COOKIE_MAX_AGE)
    return True


def signed_owner(request):
    try:
        return signing.loads(
            request.COOKIES.get(OWNER_COOKIE, ""),
            salt="league_manager.chat_agent.owner",
            max_age=COOKIE_MAX_AGE,
        )
    except signing.BadSignature:
        return None


def cookie_settings():
    return {
        "max_age": COOKIE_MAX_AGE,
        "httponly": True,
        "secure": not settings.DEBUG,
        "samesite": "Lax",
        "path": "/",
    }
