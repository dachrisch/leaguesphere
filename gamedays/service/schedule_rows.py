"""The rows of the gameday page's schedule, as plain data for the template.

The template escapes and lays them out; nothing here is markup.
"""

import pandas as pd
from django.utils.translation import gettext, gettext_noop

from gamedays.models import Gameinfo
from gamedays.service.gameday_settings import (
    AWAY,
    FIELD,
    FINISHED,
    HOME,
    ID,
    OFFICIALS_NAME,
    POINTS_AWAY,
    POINTS_HOME,
    SCHEDULED,
    STAGE,
    STANDING,
    STATUS,
)

# A Gameinfo status keeps its stored (German) value, only the rendered text is
# translated. The ``gettext_noop`` entries are what makemessages extracts.
_STATUS_LABEL_KEYS = {
    Gameinfo.STATUS_DRAFT: gettext_noop("DRAFT"),
    Gameinfo.STATUS_PUBLISHED: gettext_noop("Geplant"),
    Gameinfo.STATUS_IN_PROGRESS: gettext_noop("Gestartet"),
    "1. Halbzeit": gettext_noop("1. Halbzeit"),
    "2. Halbzeit": gettext_noop("2. Halbzeit"),
    FINISHED: gettext_noop("beendet"),
}

# Every status that is neither of these nor FINISHED is a running game.
_NOT_STARTED = {Gameinfo.STATUS_DRAFT, Gameinfo.STATUS_PUBLISHED, "", None}


def _badge(status):
    """The Bootstrap ``text-bg-*`` name of a stored status."""
    if status in _NOT_STARTED:
        return "primary"
    return "secondary" if status == FINISHED else "warning"


def status_label(status):
    """The translated display label of a stored Gameinfo status."""
    key = _STATUS_LABEL_KEYS.get(status)
    return gettext(key) if key else status


def _row(game: dict) -> dict:
    game = {key: None if pd.isna(value) else value for key, value in game.items()}
    status = game[STATUS]
    return {
        "id": game[ID],
        "start": game[SCHEDULED],
        "field": game[FIELD],
        "home": game[HOME],
        "away": game[AWAY],
        "points_home": game[POINTS_HOME],
        "points_away": game[POINTS_AWAY],
        "officials": game[OFFICIALS_NAME],
        "round": " · ".join(filter(None, (game[STAGE], game[STANDING]))),
        "status": status_label(status),
        "badge": _badge(status),
        "has_started": status not in _NOT_STARTED,
    }


def schedule_rows(schedule: pd.DataFrame) -> list[dict]:
    """One dict per game, in the order of ``get_schedule_data()``."""
    return [_row(game) for game in schedule.to_dict(orient="records")]
