"""What the all-leagues gameday list shows, as plain data for its template.

Two views: *upcoming* (from today on, ascending) and *past* (before today,
newest first, in pages). Without a season in the URL neither is cut at a year's
end; with one, both stay inside it. ``ALL`` is the whole season for old
``?showAllGames=true`` links. The number of queries does not depend on the
number of gamedays.
"""

from __future__ import annotations

import datetime
from dataclasses import dataclass
from itertools import groupby

from django.db.models import Count, QuerySet
from django.db.models.functions import ExtractYear

from gamedays.models import Gameday
from gamedays.service import liveticker_hooks
from gamedays.service.draft_visibility import hide_drafts

UPCOMING = "upcoming"
PAST = "past"
ALL = "all"

PAGE_SIZE = 30
LATEST_PAST = 10


@dataclass(frozen=True)
class ListRequest:
    """What the URL asks for. ``season`` is None when it names none."""

    season: int | None = None
    view: str = ""
    show_all: bool = False
    page: str = "1"


@dataclass(frozen=True)
class LeagueLink:
    name: str
    season: int
    gameday_count: int


@dataclass(frozen=True)
class GamedayList:
    view: str
    season: int
    seasons: list[int]
    leagues: list[LeagueLink]
    gamedays: list[Gameday]
    # Nothing is upcoming: ``gamedays`` holds the latest past ones instead.
    is_fallback: bool = False
    page: int = 1
    page_count: int = 1


def build_gameday_list(
    actor, today: datetime.date, asked: ListRequest = ListRequest()
) -> GamedayList:
    visible = hide_drafts(Gameday.objects.all(), actor)
    seasons = _seasons(visible)
    season = asked.season
    if season is None:
        # An empty current year would be an empty page: take the latest year
        # that has gamedays.
        season = today.year if today.year in seasons or not seasons else seasons[0]
    in_scope = visible if asked.season is None else _of_year(visible, season)
    past = in_scope.filter(date__lt=today)

    view = _view(asked, today)
    shown: dict = {}
    if view == ALL:
        gamedays = _rows(_of_year(visible, season).order_by("date", "name"))
    elif view == PAST:
        days = list(
            past.order_by("-date").values_list("date").annotate(count=Count("pk"))
        )
        if asked.season is None and days:
            # In January the newest past gamedays are last season's.
            season = days[0][0].year
        pages = split_days(days, PAGE_SIZE)
        number = _page_number(asked.page, len(pages))
        shown = {"page": number, "page_count": len(pages)}
        gamedays = _page_rows(past, pages[number - 1]) if pages else []
    else:
        gamedays = _rows(in_scope.filter(date__gte=today).order_by("date", "name"))
        if not gamedays:
            shown = {"is_fallback": True}
            gamedays = _rows(past.order_by("-date", "name")[:LATEST_PAST])

    _add_today_status(gamedays)
    return GamedayList(
        view=view,
        season=season,
        seasons=seasons,
        leagues=_leagues(visible, season, only_season=asked.season is not None),
        gamedays=gamedays,
        **shown,
    )


def split_days(
    days: list[tuple[datetime.date, int]], size: int
) -> list[list[datetime.date]]:
    """``(date, gameday count)`` in pages of up to ``size`` gamedays.

    A day is never torn apart; one with more than ``size`` is a page by itself.
    """
    pages: list[list[datetime.date]] = []
    used = 0
    for date, count in days:
        if not pages or used + count > size:
            pages.append([])
            used = 0
        pages[-1].append(date)
        used += count
    return pages


def _view(asked: ListRequest, today: datetime.date) -> str:
    if asked.show_all:
        return ALL
    if asked.view in (UPCOMING, PAST):
        return asked.view
    # Nothing is upcoming in a past season.
    is_past_season = asked.season is not None and asked.season < today.year
    return PAST if is_past_season else UPCOMING


def _page_number(asked: str, count: int) -> int:
    try:
        number = int(asked)
    except ValueError:
        number = 1
    return max(1, min(number, count))


def _seasons(visible: QuerySet[Gameday]) -> list[int]:
    return list(
        visible.annotate(year=ExtractYear("date"))
        .values_list("year", flat=True)
        .distinct()
        .order_by("-year")
    )


def _of_year(gamedays: QuerySet[Gameday], year: int) -> QuerySet[Gameday]:
    # ``year`` comes from the URL; the ORM raises on one outside the calendar.
    if not datetime.MINYEAR <= year <= datetime.MAXYEAR:
        return gamedays.none()
    return gamedays.filter(date__year=year)


def _rows(gamedays: QuerySet[Gameday]) -> list[Gameday]:
    return list(
        gamedays.select_related("league").annotate(game_count=Count("gameinfo"))
    )


def _page_rows(past: QuerySet[Gameday], days: list[datetime.date]) -> list[Gameday]:
    return _rows(past.filter(date__range=(days[-1], days[0])).order_by("-date", "name"))


def _add_today_status(gamedays: list[Gameday]) -> None:
    """One shared query (cached for 30 s) covers every row."""
    statuses = liveticker_hooks.today_statuses()
    for gameday in gamedays:
        gameday.today_status = statuses.get(gameday.pk)


def _leagues(
    visible: QuerySet[Gameday], season: int, *, only_season: bool
) -> list[LeagueLink]:
    """The leagues to choose from, each with the season its link opens.

    A list that is not bound to a season runs into the next ones, so a league
    that only starts there is offered with its first season from ``season`` on.
    """
    if only_season:
        gamedays = _of_year(visible, season)
    else:
        gamedays = visible.filter(date__gte=datetime.date(season, 1, 1))
    counts = (
        gamedays.annotate(year=ExtractYear("date"))
        .values_list("league__name", "year")
        .annotate(count=Count("pk"))
        .order_by("league__name", "year")
    )
    return [
        LeagueLink(*next(rows)) for _, rows in groupby(counts, key=lambda row: row[0])
    ]
