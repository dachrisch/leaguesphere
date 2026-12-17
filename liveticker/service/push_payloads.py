"""Notification content for a fan push, rendered when it is sent (F2).

The outbox stores the milestone, not the text: a touchdown alert is delayed
45 s, so the score in the message must be the one at send time. This module
therefore formats only what the sender resolved -- team short names, score,
match context -- and never reads player data.
"""

from django.utils.translation import gettext

from gameevents.service.vocabulary import TOUCHDOWN
from gamedays.models import GamedayNotice

from liveticker.models import PushOutbox

KIND_LABELS = {
    PushOutbox.KIND_KICKOFF: "Anstoß",
    PushOutbox.KIND_TOUCHDOWN: TOUCHDOWN,
    PushOutbox.KIND_FINAL: "Endstand",
}


def milestone_payload(kind, home, away, home_score, away_score, gameday_name, url):
    """The title/body/url of one milestone.

    ``home_score``/``away_score`` are the values at send time; the title is
    the ticker's own compact form so the notification matches the page.
    """
    label = KIND_LABELS.get(kind, kind)
    return {
        "title": f"{home} {home_score}:{away_score} {away}",
        "body": f"{label} · {gameday_name}",
        "url": url,
    }


def notice_payload(notice_kind, message, gameday_name, url):
    """The title/body of a gameday notice; a cancellation says so."""
    cancelled = notice_kind == GamedayNotice.KIND_CANCEL
    label = gettext("Absage") if cancelled else gettext("Hinweis")
    return {
        "title": f"{label} · {gameday_name}",
        "body": message,
        "url": url,
    }
