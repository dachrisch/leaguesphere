import re

from django.urls import reverse

from league_manager.chat_agent import data_access
from league_manager.chat_agent.help_tools import search_help_topics
from league_manager.help.registry import get_topic, localized

MAX_MESSAGE_LENGTH = 4000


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


def _authenticated(user):
    return bool(user is not None and user.is_authenticated)


def route_message(message, user=None):
    """Route without exposing private app data or staff-only help content."""
    normalized = " ".join(message.lower().split())
    if any(pattern.search(normalized) for pattern in APP_DATA_PATTERNS):
        if _authenticated(user):
            return data_access.answer_for_query(
                user, normalized
            ) or data_access.unavailable_answer(user, normalized)
        return _sign_in_result("app_data")
    if BUG_PATTERN.search(normalized):
        if not _authenticated(user):
            return _sign_in_result("bug_or_feature")
        # A signed-in user is never asked to sign in: offer the help topics
        # that match the problem instead.
        return {
            "intent": "bug_or_feature",
            "action": "suggestions",
            "reply": "Diese Hilfethemen passen vielleicht zu deinem Anliegen:",
            "login_url": None,
            "topic_slug": None,
            "suggestions": search_help_topics(message, user=user, limit=3),
        }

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
