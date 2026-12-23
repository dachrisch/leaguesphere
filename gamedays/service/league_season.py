"""A league's season as the dashboard and the statistics page see it.

A "season" is the calendar year of the gameday date. Every read goes through
``hide_drafts``, so no count, date or list can leak a draft gameday.
"""

from __future__ import annotations

import datetime

from django.db.models import QuerySet
from django.db.models.functions import ExtractYear

from gamedays.models import Gameday, League, Season
from gamedays.service.draft_visibility import hide_drafts


def _league_gamedays(league_name: str, actor) -> QuerySet[Gameday]:
    return hide_drafts(Gameday.objects.filter(league__name=league_name), actor)


def season_gamedays(league_name: str, year: int, actor) -> QuerySet[Gameday]:
    """The visible gamedays of ``year``, ordered by date, name and id."""
    # ``year`` comes from the URL; the ORM raises on one outside the calendar.
    if not datetime.MINYEAR <= year <= datetime.MAXYEAR:
        return Gameday.objects.none()
    return (
        _league_gamedays(league_name, actor)
        .filter(date__year=year)
        .order_by("date", "name", "pk")
    )


def counted(qs: QuerySet[Gameday]) -> QuerySet[Gameday]:
    """Without finals and relegation gamedays."""
    return qs.exclude(name__icontains="Final").exclude(name__icontains="Relegation")


def season_years(league_name: str, actor) -> list[int]:
    """The years with visible gamedays of the league, newest first."""
    return list(
        _league_gamedays(league_name, actor)
        .annotate(year=ExtractYear("date"))
        .values_list("year", flat=True)
        .distinct()
        .order_by("-year")
    )


def league_names(year: int, actor) -> QuerySet:
    """The names of the leagues with visible gamedays in ``year``, sorted."""
    if not datetime.MINYEAR <= year <= datetime.MAXYEAR:
        return Gameday.objects.none().values_list("league__name", flat=True)
    return (
        hide_drafts(Gameday.objects.filter(date__year=year), actor)
        .values_list("league__name", flat=True)
        .distinct()
        .order_by("league__name")
    )


def season_record(league_name: str, year: int, actor) -> Season | None:
    """The ``Season`` holding league config and standings for ``year``.

    It is the season of the year's latest visible gameday, else the season
    named like the year.
    """
    return season_and_league_ids(league_name, year, actor)[0]


def season_and_league_ids(
    league_name: str, year: int, actor
) -> tuple[Season | None, list[int]]:
    """``season_record`` and the ids of the leagues it is looked up for.

    Neither league nor season names are unique, so a league config is found by
    ids: the league of that latest gameday, else every league of the name.
    """
    latest = (
        season_gamedays(league_name, year, actor)
        .select_related("season")
        .order_by("-date", "-pk")
        .first()
    )
    if latest is not None:
        return latest.season, [latest.league_id]
    season = Season.objects.filter(name=str(year)).first()
    if season is None:
        return None, []
    leagues = League.objects.filter(name=league_name).order_by("pk")
    return season, list(leagues.values_list("pk", flat=True))
