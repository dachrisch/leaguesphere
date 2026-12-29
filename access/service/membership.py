"""Which leagues an actor belongs to, from its grants (R1-6, R6-2, R4-1).

One function, ``membership()``, serves ``/api/me/leagues/``, ``/api/me/permissions/``,
the league switcher (``access/views/switch.py``) and the role management
pages: membership comes from league grants, team grants in the team's current
league (D32), and every league for ``SYSTEM_ADMIN``.

It reads the actor's grants (one query, the kernel's cached ``grants_for``)
and then one more query, a UNION of the leagues the grants or the caller name
and every ``SeasonLeagueTeam`` row of the granted teams. Two queries at most,
for any number of grants.
"""

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Dict, FrozenSet, Iterable, List, Optional, Set

from django.db.models import CharField, F, IntegerField, Q, Value

from access import actions as catalogue
from access.policy import Held, grants_for
from access.service.rollout import modes_for
from core.authz import ON, Actor
from gamedays.models import Club, League, SeasonLeagueTeam, Team


@dataclass
class LeagueInfo:
    slug: str
    name: str


@dataclass
class TeamInfo:
    name: str = ""
    seasons: Dict[str, Set[int]] = field(default_factory=lambda: defaultdict(set))

    @property
    def current_leagues(self) -> FrozenSet[int]:
        """The leagues of the newest season the team appears in (D32).

        The rule of ``gamedays.service.season.current_league_ids``, applied to
        rows this module already holds (one UNION query, R54); keep the two alike.
        """
        if not self.seasons:
            return frozenset()
        return frozenset(self.seasons[max(self.seasons)])


class World:
    """What one query tells about the actor's leagues, teams and clubs."""

    def __init__(self, everything: bool, league_ids, slug, team_ids, club_ids=()):
        self.leagues: Dict[int, LeagueInfo] = {}
        self.teams: Dict[int, TeamInfo] = {tid: TeamInfo() for tid in team_ids}
        self.clubs: Dict[int, TeamInfo] = {cid: TeamInfo() for cid in club_ids}
        if not (everything or league_ids or slug or team_ids or club_ids):
            return
        for row in _rows(everything, league_ids, slug, team_ids, club_ids):
            (
                league_id,
                league_slug,
                league_name,
                team_id,
                team_name,
                season,
                club_id,
                club_name,
            ) = row
            if league_id is not None:
                self.leagues[league_id] = LeagueInfo(league_slug, league_name)
            if team_id is not None:
                self.teams.setdefault(team_id, TeamInfo()).name = team_name
            if club_id is not None:
                self.clubs.setdefault(club_id, TeamInfo()).name = club_name
            if season is not None:
                self.teams[team_id].seasons[season].add(league_id)
                if club_id is not None:
                    self.clubs[club_id].seasons[season].add(league_id)

    def league_by_slug(self, slug: str) -> Optional[int]:
        return next((pk for pk, lg in self.leagues.items() if lg.slug == slug), None)


def _rows(everything: bool, league_ids, slug, team_ids, club_ids=()):
    """The one query: leagues (named or all), the granted teams and clubs, and
    their SLT rows, as one UNION."""
    named = Q(pk__in=league_ids)
    if slug:
        named |= Q(slug=slug)
    leagues = (
        (League.objects.all() if everything else League.objects.filter(named))
        .annotate(
            team=Value(None, output_field=IntegerField()),
            team_name=Value(None, output_field=CharField()),
            season=Value(None, output_field=CharField()),
            club=Value(None, output_field=IntegerField()),
            club_name=Value(None, output_field=CharField()),
        )
        .values_list(
            "pk",
            "slug",
            "name",
            "team",
            "team_name",
            "season",
            "club",
            "club_name",
        )
    )
    memberships = (
        SeasonLeagueTeam.teams.through.objects.filter(team_id__in=team_ids)
        .annotate(
            c_club=Value(None, output_field=IntegerField()),
            c_club_name=Value(None, output_field=CharField()),
        )
        .values_list(
            "seasonleagueteam__league_id",
            "seasonleagueteam__league__slug",
            "seasonleagueteam__league__name",
            "team_id",
            "team__name",
            "seasonleagueteam__season__slug",
            "c_club",
            "c_club_name",
        )
    )
    names = (
        Team.objects.filter(pk__in=team_ids)
        .annotate(
            c_league=Value(None, output_field=IntegerField()),
            c_slug=Value(None, output_field=CharField()),
            c_name=Value(None, output_field=CharField()),
            c_team=F("pk"),
            c_team_name=F("name"),
            c_season=Value(None, output_field=CharField()),
            c_club=Value(None, output_field=IntegerField()),
            c_club_name=Value(None, output_field=CharField()),
        )
        .values_list(
            "c_league",
            "c_slug",
            "c_name",
            "c_team",
            "c_team_name",
            "c_season",
            "c_club",
            "c_club_name",
        )
    )
    club_rows = SeasonLeagueTeam.teams.through.objects.filter(
        team__club_id__in=club_ids
    ).values_list(
        "seasonleagueteam__league_id",
        "seasonleagueteam__league__slug",
        "seasonleagueteam__league__name",
        "team_id",
        "team__name",
        "seasonleagueteam__season__slug",
        "team__club_id",
        "team__club__name",
    )
    sg_club_rows = SeasonLeagueTeam.teams.through.objects.filter(
        team__is_sg=True, team__sg_clubs__pk__in=club_ids
    ).values_list(
        "seasonleagueteam__league_id",
        "seasonleagueteam__league__slug",
        "seasonleagueteam__league__name",
        "team_id",
        "team__name",
        "seasonleagueteam__season__slug",
        "team__sg_clubs__pk",
        "team__sg_clubs__name",
    )
    plain_clubs = (
        Club.objects.filter(pk__in=club_ids)
        .filter(teams__isnull=True)
        # Club.Meta orders by name, which is not allowed in a UNION subquery.
        .order_by()
        .annotate(
            c_league=Value(None, output_field=IntegerField()),
            c_slug=Value(None, output_field=CharField()),
            c_name=Value(None, output_field=CharField()),
            c_team=Value(None, output_field=IntegerField()),
            c_team_name=Value(None, output_field=CharField()),
            c_season=Value(None, output_field=CharField()),
            c_club=F("pk"),
            c_club_name=F("name"),
        )
        .values_list(
            "c_league",
            "c_slug",
            "c_name",
            "c_team",
            "c_team_name",
            "c_season",
            "c_club",
            "c_club_name",
        )
    )
    return list(
        leagues.union(
            memberships, names, club_rows, sg_club_rows, plain_clubs, all=True
        )
    )


def split(held: Iterable[Held]):
    """``(platform, league, team, club)`` grants."""
    held = list(held)
    platform = [h for h in held if h.scope == catalogue.PLATFORM]
    league = [h for h in held if h.scope == catalogue.LEAGUE]
    team = [h for h in held if h.scope == catalogue.TEAM]
    club = [h for h in held if h.scope == catalogue.CLUB]
    return platform, league, team, club


@dataclass
class Membership:
    """The actor's grants split by scope, and the one query's ``World``."""

    platform: List[Held]
    league: List[Held]
    team: List[Held]
    world: World
    club: List[Held] = field(default_factory=list)

    @property
    def system_admin(self) -> bool:
        return any(h.preset == "SYSTEM_ADMIN" for h in self.platform)

    def league_ids(self) -> Set[int]:
        """Every league the actor belongs to (and the world knows)."""
        ids = (
            set(self.world.leagues)
            if self.system_admin
            else {h.league_id for h in self.league}
        )
        for h in self.team:
            ids |= self.world.teams[h.team_id].current_leagues
        for h in self.club:
            ids |= self.world.clubs[h.club_id].current_leagues
        return {pk for pk in ids if pk in self.world.leagues}


def sole_league_id(actor: Actor) -> Optional[int]:
    """The only league the actor belongs to, or ``None`` when none or several.

    A single-league account has no league switcher (nothing to choose), so the
    request middleware treats its league as active when the session names no
    league: its league-scoped menus and object-less pages would otherwise see
    no active tenant. While every area is off nothing league-scoped changes,
    so no grants are read and ``None`` is returned.
    """
    if not any(mode == ON for (_key, _area), mode in modes_for(actor).items()):
        return None
    platform, league, team, club = split(grants_for(actor))
    if any(h.preset == "SYSTEM_ADMIN" for h in platform):
        return None
    ids = {h.league_id for h in league}
    if team or club:
        ids |= membership(actor, all_leagues=False).league_ids()
    return next(iter(ids)) if len(ids) == 1 else None


def membership(
    actor: Actor,
    *,
    slug: Optional[str] = None,
    extra_league_ids: Iterable[int] = (),
    all_leagues: Optional[bool] = None,
) -> Membership:
    """The actor's membership: two queries at most.

    ``slug`` also loads that league, so a caller can tell an unknown league
    from one the actor is not in; ``extra_league_ids`` loads more leagues by
    id. ``all_leagues`` loads every league; by default it does so for a
    ``SYSTEM_ADMIN``, who belongs to every league (D5).
    """
    platform, league, team, club = split(grants_for(actor))
    if all_leagues is None:
        all_leagues = any(h.preset == "SYSTEM_ADMIN" for h in platform)
    world = World(
        all_leagues,
        {h.league_id for h in league} | set(extra_league_ids),
        slug,
        {h.team_id for h in team},
        {h.club_id for h in club},
    )
    return Membership(platform, league, team, world, club)
