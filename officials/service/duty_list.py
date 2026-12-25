"""What "Alle Einsätze" shows: which gamedays, in which order, and the search.

``GameOfficialListView`` decides who sees which rows. The helpers here put the
rows (duties) in order: a page holds whole gamedays, so one light query lists
the gamedays with their counts and only the rows of the current page are loaded.
"""

import re
from dataclasses import dataclass
from datetime import date
from itertools import groupby
from operator import itemgetter
from typing import Iterable, List

from django.db.models import Count, F, Q, QuerySet, Value
from django.db.models.functions import Concat

from gamedays.models import Gameresult
from officials.service.crew_positions import DEFAULT_CREW_POSITIONS

GAMEDAYS_PER_PAGE = 10
SEARCH_MIN_LENGTH = 2
SEARCH_MAX_LENGTH = 60

GAMEDAY = "gameinfo__gameday_id"
GAMEDAY_DATE = "gameinfo__gameday__date"
SCHEDULED = "gameinfo__scheduled"
FIELD = "gameinfo__field"
LEAGUE_NAME = "gameinfo__gameday__league__name"
OFFICIAL_TEAM = "official__team__description"

#: What the grouped list reads of a row beyond the serializer's fields.
DISPLAY_FIELDS = (SCHEDULED, FIELD, LEAGUE_NAME, OFFICIAL_TEAM)

_POSITIONS = [crew["position"] for crew in DEFAULT_CREW_POSITIONS]


@dataclass(frozen=True)
class GamedayEntry:
    id: int
    upcoming: bool
    duties: int
    open: int


def gameday_entries(duties: QuerySet, today: date) -> List[GamedayEntry]:
    """The gamedays of ``duties`` in page order, one query.

    Today and later first, the nearest on top; then the past, newest first,
    because duties are looked after right after a gameday.
    """
    rows = (
        duties.order_by()
        .values(GAMEDAY, GAMEDAY_DATE)
        .annotate(duties=Count("pk"), open=Count("pk", filter=Q(official=None)))
    )

    def position(row):
        days = (row[GAMEDAY_DATE] - today).days
        return (days < 0, abs(days), row[GAMEDAY])

    return [
        GamedayEntry(
            id=row[GAMEDAY],
            upcoming=row[GAMEDAY_DATE] >= today,
            duties=row["duties"],
            open=row["open"],
        )
        for row in sorted(rows, key=position)
    ]


def _crew_order(row: dict):
    position = row["position"]
    known = position in _POSITIONS
    return (_POSITIONS.index(position) if known else len(_POSITIONS), position)


def _games(rows: Iterable[dict]) -> List[dict]:
    ordered = sorted(
        rows, key=lambda row: (row["scheduled"], row["field"], int(row["gameinfo_id"]))
    )
    return [
        # What a row says about its game is the same in every row of the game.
        {"about": crew[0], "duties": sorted(crew, key=_crew_order)}
        for crew in (
            list(group) for _, group in groupby(ordered, itemgetter("gameinfo_id"))
        )
    ]


def group_duties(
    entries: Iterable[GamedayEntry], rows: Iterable[dict], *, expand_all: bool
) -> List[dict]:
    """``rows`` by gameday and game, in the order of ``entries``.

    Sections (upcoming, past) hold gamedays, those hold games with their crew.
    Unless ``expand_all``, only the first gameday and the visitor's own ones
    start unfolded.
    """
    by_gameday = {}
    for row in rows:
        by_gameday.setdefault(int(row["gameday_id"]), []).append(row)
    sections = []
    for index, entry in enumerate(entries):
        duties = by_gameday.get(entry.id)
        if not duties:  # reassigned since the gamedays were counted
            continue
        if not sections or sections[-1]["upcoming"] != entry.upcoming:
            sections.append({"upcoming": entry.upcoming, "gamedays": []})
        sections[-1]["gamedays"].append(
            {
                "id": entry.id,
                "name": duties[0]["gameday_name"],
                "date": duties[0]["date"],
                "league": duties[0]["league"],
                "duties": len(duties),
                "open": entry.open,
                "games": _games(duties),
                "expanded": expand_all
                or index == 0
                or any(row["is_own_row"] or row["is_own_open_row"] for row in duties),
            }
        )
    return sections


def search_term(raw: str | None) -> str:
    """The ``q`` parameter with single spaces and a bounded length."""
    return " ".join((raw or "").split())[:SEARCH_MAX_LENGTH].strip()


def duties_by_person(duties: QuerySet, term: str) -> QuerySet:
    """The rows found by their person: every word of ``term``, in any order, is
    in the shown name (the official's, or the typed one while nobody is
    assigned), or the official's team holds ``term``.

    Not every visitor reads every name. Pass only the rows whose name the
    visitor sees on to ``search_duties``, or a hit gives a masked name away.
    """
    words = [word for word in re.split(r"[\s,;]+", term) if word]
    if not words:
        return duties.none()
    official, typed = Q(), Q(official=None)
    for word in words:
        official &= Q(official_name__icontains=word)
        typed &= Q(name__icontains=word)
    return duties.annotate(
        official_name=Concat(
            F("official__first_name"), Value(" "), F("official__last_name")
        )
    ).filter(official | typed | Q(official__team__description__icontains=term))


def search_duties(duties: QuerySet, term: str, person_ids: Iterable[int]) -> QuerySet:
    """The rows whose gameday, crew or playing team holds ``term``, plus
    ``person_ids``: the readable ones of ``duties_by_person``."""
    games = Gameresult.objects.filter(team__description__icontains=term)
    return duties.filter(
        Q(gameinfo__gameday__name__icontains=term)
        | Q(gameinfo__officials__description__icontains=term)
        | Q(gameinfo__in=games.values("gameinfo"))
        | Q(pk__in=person_ids)
    )
