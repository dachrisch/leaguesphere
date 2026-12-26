"""What the all-leagues gameday list shows, as plain data for its template.

Two views in pages: *upcoming* (from today on, ascending) and *past* (before
today, newest first). Without a season in the URL neither is cut at a year's
end; with one, both stay inside it. ``ALL`` is the whole season for old
``?showAllGames=true`` links. The number of queries does not depend on the
number of gamedays.
"""

from __future__ import annotations

import datetime
from dataclasses import dataclass
from urllib.parse import urlencode

from django.db.models import Count, QuerySet
from django.db.models.functions import ExtractYear

from gamedays.models import Gameday
from gamedays.service import liveticker_hooks
from gamedays.service.draft_visibility import hide_drafts

UPCOMING = "upcoming"
PAST = "past"
ALL = "all"

# A date and its number of gamedays.
Day = tuple[datetime.date, int]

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
class Shown:
    """The gamedays on this page of a view."""

    gamedays: list[Gameday]
    page: int = 1
    page_count: int = 1
    # Nothing is upcoming: ``gamedays`` holds the latest past ones instead.
    is_fallback: bool = False


@dataclass(frozen=True)
class GamedayList:
    view: str
    season: int
    seasons: list[int]
    leagues: list[LeagueLink]
    shown: Shown


def build_gameday_list(
    actor, today: datetime.date, asked: ListRequest = ListRequest()
) -> GamedayList:
    visible = hide_drafts(Gameday.objects.all(), actor)
    seasons = _seasons(visible)
    is_bound = asked.season is not None
    season = asked.season if is_bound else _default_season(seasons, today)
    in_scope = _of_year(visible, season) if is_bound else visible

    view = _view(asked, today)
    if view == ALL:
        whole_season = _of_year(visible, season)
        shown = Shown(_rows(whole_season.order_by("date", "name")))
    elif view == PAST:
        days = _days(in_scope.filter(date__lt=today).order_by("-date"))
        if days and not is_bound:
            # In January the newest past gamedays are last season's.
            season = days[0][0].year
        shown = _past(in_scope, days, asked.page)
    else:
        shown = _upcoming(in_scope, today, asked.page)

    _add_today_status(shown.gamedays)
    return GamedayList(
        view=view,
        season=season,
        seasons=seasons,
        leagues=_leagues(in_scope, season, shown.gamedays, is_bound=is_bound),
        shown=shown,
    )


def split_days(days: list[Day], size: int) -> list[list[datetime.date]]:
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


def default_view(season: int | None, today: datetime.date) -> str:
    """The view a URL without ``?view=`` opens: a past season has no upcoming."""
    return PAST if season is not None and season < today.year else UPCOMING


def list_url(
    path: str, default: str, view: str, page: int = 1, *, is_extern: bool = False
) -> str:
    """The one URL of a page of a view; ``default`` is the view of bare ``path``."""
    query: dict = {}
    if view == ALL:
        query["showAllGames"] = "true"
    elif view != default:
        query["view"] = view
    if page > 1:
        query["page"] = page
    if is_extern:
        query["isExtern"] = 1
    return f"{path}?{urlencode(query)}" if query else path


def _view(asked: ListRequest, today: datetime.date) -> str:
    if asked.show_all:
        return ALL
    if asked.view in (UPCOMING, PAST):
        return asked.view
    return default_view(asked.season, today)


def _default_season(seasons: list[int], today: datetime.date) -> int:
    """The first season with gamedays from this year on, else the latest one."""
    coming = [year for year in seasons if year >= today.year]
    if coming:
        return min(coming)
    return max(seasons, default=today.year)


def _upcoming(in_scope: QuerySet[Gameday], today: datetime.date, asked: str) -> Shown:
    days = _days(in_scope.filter(date__gte=today).order_by("date"))
    if not days:
        return _latest_past(in_scope, today)
    # Today stands on top of page 1 and does not take room from it.
    pages = split_days([day for day in days if day[0] != today], PAGE_SIZE) or [[]]
    if days[0][0] == today:
        pages[0].insert(0, today)
    number = _page_number(asked, len(pages))
    rows = _of_days(in_scope, pages[number - 1]).order_by("date", "name")
    return Shown(_rows(rows), number, len(pages))


def _past(in_scope: QuerySet[Gameday], days: list[Day], asked: str) -> Shown:
    if not days:
        return Shown([])
    pages = split_days(days, PAGE_SIZE)
    number = _page_number(asked, len(pages))
    rows = _of_days(in_scope, pages[number - 1]).order_by("-date", "name")
    return Shown(_rows(rows), number, len(pages))


def _latest_past(in_scope: QuerySet[Gameday], today: datetime.date) -> Shown:
    """Whole days, newest first, until there are ``LATEST_PAST`` gamedays."""
    dates: list[datetime.date] = []
    total = 0
    for date, count in _days(in_scope.filter(date__lt=today).order_by("-date")):
        if total >= LATEST_PAST:
            break
        dates.append(date)
        total += count
    if not dates:
        return Shown([])
    rows = _of_days(in_scope, dates).order_by("-date", "name")
    return Shown(_rows(rows), is_fallback=True)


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


def _days(gamedays: QuerySet[Gameday]) -> list[Day]:
    return list(gamedays.values_list("date").annotate(count=Count("pk")))


def _of_days(
    gamedays: QuerySet[Gameday], days: list[datetime.date]
) -> QuerySet[Gameday]:
    """``days`` are neighbours in the list, in either direction."""
    return gamedays.filter(date__range=(min(days), max(days)))


def _add_today_status(gamedays: list[Gameday]) -> None:
    """One shared query (cached for 30 s) covers every row."""
    statuses = liveticker_hooks.today_statuses()
    for gameday in gamedays:
        gameday.today_status = statuses.get(gameday.pk)


def _leagues(
    in_scope: QuerySet[Gameday], season: int, shown: list[Gameday], *, is_bound: bool
) -> list[LeagueLink]:
    """The leagues to choose from, each with the season its link opens.

    A list that is not bound to a season runs into other ones. It offers every
    league from its first season on (or from ``season``, if that is earlier),
    linked to the league's next season from ``season`` on, else its latest.
    """
    if not is_bound:
        first = min([season, *(gameday.date.year for gameday in shown)])
        in_scope = in_scope.filter(date__gte=datetime.date(first, 1, 1))
    counts: dict[str, dict[int, int]] = {}
    for name, year, count in (
        in_scope.annotate(year=ExtractYear("date"))
        .values_list("league__name", "year")
        .annotate(count=Count("pk"))
        .order_by("league__name", "year")
    ):
        counts.setdefault(name, {})[year] = count
    links = []
    for name, by_year in counts.items():
        year = min((y for y in by_year if y >= season), default=max(by_year))
        links.append(LeagueLink(name, year, by_year[year]))
    return links
