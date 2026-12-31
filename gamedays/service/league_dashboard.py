"""Everything the league dashboard shows about one league season.

``build_dashboard`` returns plain data, so the templates never query. Gameday
reads go through ``league_season`` and therefore hide drafts; ticker and
standings come through the hooks.
"""

from __future__ import annotations

import datetime
import logging
import re
from dataclasses import dataclass

from django.db.models import Count, Q
from django.utils import timezone

from gamedays.models import Gameinfo, League, Season, Team
from gamedays.service import league_table_hooks, liveticker_hooks
from gamedays.service.league_season import (
    counted,
    season_and_league_ids,
    season_gamedays,
    season_years,
)
from gamedays.service.team_name_history import (
    NAME_HISTORY_PREFETCH,
    season_reference_date,
    team_name_as_of,
)
from gamedays.service.wrapper.gameinfo_wrapper import (
    STATUS_FIRST_HALF,
    STATUS_HALFTIME,
)

logger = logging.getLogger(__name__)

# ``league_table``'s group label for a team without a finished game.
UNPLAYED_GROUP = "Initial"

LIVE_STATUSES = (STATUS_FIRST_HALF, STATUS_HALFTIME)


@dataclass(frozen=True)
class GamedayRow:
    id: int
    name: str
    date: datetime.date
    address: str
    game_count: int
    # The ticker status (``badge``, ``label``, ``href``, ``live``); today only.
    status: dict | None
    # The liveticker entries of the games being played right now.
    running: list


@dataclass(frozen=True)
class TeamChip:
    team_id: int
    name: str
    initials: str
    logo_url: str | None


@dataclass(frozen=True)
class Group:
    name: str
    rows: list[dict]


@dataclass(frozen=True)
class Dashboard:
    league_name: str
    year: int
    years: list[int]
    first_date: datetime.date | None
    last_date: datetime.date | None
    team_count: int
    gameday_count: int
    gamedays_played: int
    gamedays_counted: int
    games_finished: int
    games_total: int
    today: list[GamedayRow]
    upcoming: list[GamedayRow]
    past: list[GamedayRow]
    teams: list[TeamChip]
    standings: list[Group]
    league_id: int | None
    league_slug: str
    season_slug: str
    # The league's calendar feed, for copying and for subscribing; "" if the
    # name is no league at all: no visible gameday and no config in any year.
    calendar_url: str
    webcal_url: str


def build_dashboard(league_name: str, year: int, actor) -> Dashboard:
    """The dashboard of the league's visible gamedays in ``year``."""
    gamedays = list(
        season_gamedays(league_name, year, actor)
        .select_related("league")
        .annotate(
            game_count=Count("gameinfo"),
            finished_count=Count(
                "gameinfo", filter=Q(gameinfo__status=Gameinfo.STATUS_COMPLETED)
            ),
        )
    )
    counted_ids = (
        set(
            counted(season_gamedays(league_name, year, actor)).values_list(
                "pk", flat=True
            )
        )
        if gamedays
        else set()
    )
    counted_gamedays = [gameday for gameday in gamedays if gameday.pk in counted_ids]
    season, league_ids = season_and_league_ids(league_name, year, actor)
    config = _config(league_ids, season)
    teams = _team_chips(league_ids, season, gamedays) if season else []
    today = timezone.localdate()
    if gamedays:
        league = gamedays[-1].league
    elif config is not None:
        league = config.league
    else:
        # The calendar feed is league-wide, so a real league keeps its menu in
        # an empty non-current year too. Names are not unique: the lowest id is
        # the stable pick, the same one the season list is ordered by.
        league = League.objects.filter(name=league_name).order_by("pk").first()
    calendar_url = liveticker_hooks.league_calendar_url(league.pk) if league else ""
    return Dashboard(
        league_name=league_name,
        year=year,
        years=season_years(league_name, actor),
        first_date=gamedays[0].date if gamedays else None,
        last_date=gamedays[-1].date if gamedays else None,
        team_count=len(teams),
        gameday_count=len(gamedays),
        gamedays_played=sum(1 for g in counted_gamedays if _is_played(g, today)),
        gamedays_counted=len(counted_gamedays),
        games_finished=sum(g.finished_count for g in counted_gamedays),
        games_total=sum(g.game_count for g in counted_gamedays),
        today=_today_rows([g for g in gamedays if g.date == today]),
        upcoming=[_row(g) for g in gamedays if g.date > today],
        # The sort is stable, so gamedays of one date stay ordered by name.
        past=[
            _row(g)
            for g in sorted(gamedays, key=lambda g: g.date, reverse=True)
            if g.date < today
        ],
        teams=teams,
        standings=_standings(config),
        league_id=league.pk if league else None,
        league_slug=league.slug if league else "",
        season_slug=season.slug if season else "",
        calendar_url=calendar_url,
        # ``webcal`` makes the calendar app subscribe instead of importing once.
        webcal_url=re.sub(r"^https?:", "webcal:", calendar_url),
    )


def _is_played(gameday, today: datetime.date) -> bool:
    """Its date is past, or (on the day itself) all of its games are finished."""
    return gameday.date < today or 0 < gameday.game_count == gameday.finished_count


def _config(league_ids: list[int], season: Season | None):
    """The league config of ``season``; names are not unique, so found by ids."""
    # An empty list of pairs would not filter the configs at all.
    if season is None or not league_ids:
        return None
    configs = league_table_hooks.league_season_configs_for_pairs(
        [(league_id, season.pk) for league_id in league_ids]
    )
    return configs[0] if configs else None


def _row(gameday, status: dict | None = None, running: list | None = None):
    return GamedayRow(
        id=gameday.pk,
        name=gameday.name,
        date=gameday.date,
        address=gameday.address,
        game_count=gameday.game_count,
        status=status,
        running=running or [],
    )


def _today_rows(gamedays) -> list[GamedayRow]:
    """Today's rows with their ticker status and, if live, the running games."""
    if not gamedays:
        return []
    statuses = liveticker_hooks.today_statuses()
    live_ids = [g.pk for g in gamedays if statuses.get(g.pk, {}).get("live")]
    running = {}
    if live_ids:
        for game in liveticker_hooks.live_feed(live_ids):
            if game["status"] in LIVE_STATUSES:
                running.setdefault(game["gameday"]["id"], []).append(game)
    # The feed orders by slot only; games of one slot would swap between reloads.
    for games in running.values():
        games.sort(key=lambda game: game["field"])
    return [_row(g, statuses.get(g.pk), running.get(g.pk)) for g in gamedays]


def _team_chips(league_ids: list[int], season: Season, gamedays) -> list[TeamChip]:
    """The assigned teams, else the teams playing on the gamedays.

    ``league_ids`` is the same set the config and the standings use: league
    names are not unique, so filtering by name could show another league's
    teams next to its table.
    """
    teams = list(
        Team.objects.filter(
            seasonleagueteam__season=season,
            seasonleagueteam__league_id__in=league_ids,
        )
        .distinct()
        # ``display_logo`` falls back to the club's logo.
        .select_related("club")
        .prefetch_related(NAME_HISTORY_PREFETCH)
    )
    if not teams and gamedays:
        teams = list(
            Team.objects.filter(
                gameresult__gameinfo__gameday__in=[g.pk for g in gamedays]
            )
            # Schedule placeholders such as "Gewinner HF1".
            .exclude(location="dummy")
            .distinct()
            .select_related("club")
            .prefetch_related(NAME_HISTORY_PREFETCH)
        )
    if not teams:
        return []
    on_date = season_reference_date(season)
    chips = []
    for team in teams:
        name = team_name_as_of(team, on_date)
        logo = team.display_logo
        chips.append(
            TeamChip(
                team_id=team.pk,
                name=name,
                initials=_initials(name),
                logo_url=logo.url if logo else None,
            )
        )
    return sorted(chips, key=lambda chip: chip.name.casefold())


def _initials(name: str) -> str:
    """The first letter or digit of each of the first two words."""
    letters = [
        next((char for char in word if char.isalnum()), "") for word in name.split()
    ]
    return "".join([letter for letter in letters if letter][:2]).upper()


def _standings(config) -> list[Group]:
    """The league table per group; empty without a config, ruleset or rows.

    Teams without a finished game are not ranked.
    """
    # A config loses its ruleset when that is deleted; no table can be ranked.
    if config is None or config.ruleset_id is None:
        return []
    try:
        # Level teams share a rank, as on the league table page.
        [table] = league_table_hooks.build_standings([config], shared_ranks=True)
    except Exception:  # a tile may never take the whole page down
        # An unexpected ranking error: the page stays, the table goes.
        logger.exception("standings of league season config %s failed", config.pk)
        return []
    groups: dict[str, list[dict]] = {}
    for row in table["rows"]:
        if row["group"] != UNPLAYED_GROUP:
            groups.setdefault(row["group"], []).append(row)
    return [Group(name=name, rows=rows) for name, rows in groups.items()]
