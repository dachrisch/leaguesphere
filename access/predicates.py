"""Object predicates the kernel rules use (R1-3).

Each predicate takes the object it is about. Games are ``Gameinfo`` rows: pass
them with ``select_related("gameday")`` so resolving the gameday costs no query.
Results that need a query are cached on ``actor.cache`` so one request asks the
database once per fact.
"""

import datetime
from typing import Any, FrozenSet, Optional

from django.db.models import Exists, OuterRef, Q
from django.utils import timezone

from core.authz import Actor
from gameday_designer.models import ScheduleTemplate
from gamedays.models import (
    Association,
    Club,
    Gameday,
    Gameinfo,
    Gameresult,
    League,
    SeasonLeagueTeam,
    Team,
)
from gamedays.service.season import association_league_ids, current_league_ids
from officials.models import OfficialGamedaySignup, OfficialLicenseHistory
from officials.service.license_validity import validity_lower_bound

# A licence counts when its name is an F1-F4 level ("F2", "F2 2027", "F2-2027"):
# `officials.service.official_service.license_rank` matches ``^(F[1-4])``; this is
# the same pattern in a form every database and Python's `re` accept. "-" is the
# no-licence placeholder.
_LICENCE_LEVEL = Q(license__name__regex=r"^F[1-4]([^0-9A-Za-z_]|$)")


def pk(value: Any) -> Optional[int]:
    return value if value is None or isinstance(value, int) else value.pk


def gameday_of(obj: Any) -> Optional[Gameday]:
    """The gameday of a gameday or of a game."""
    if isinstance(obj, Gameday):
        return obj
    if isinstance(obj, Gameinfo):
        return obj.gameday
    return None


def team_of(obj: Any) -> Optional[int]:
    """The team id when the object is a team."""
    return obj.pk if isinstance(obj, Team) else None


def club_of(obj: Any) -> Optional[int]:
    """The club id when the object is a club."""
    return obj.pk if isinstance(obj, Club) else None


def team_club_id(obj: Any) -> Optional[int]:
    """The club id when the object is a team (``None`` for a clubless team)."""
    return obj.club_id if isinstance(obj, Team) else None


def team_club_ids(actor: Actor, team_id: int, team: Any = None) -> FrozenSet[int]:
    """Every club a team belongs to: its ``Team.club`` or its SG member clubs.

    An SG team is co-owned by 2-5 clubs and has no single ``Team.club``. The
    answer is cached once per actor/request; a provided non-SG Team instance
    needs no query, keeping the existing club checks' query count unchanged.
    """
    key = ("team_club_ids", int(team_id))
    cached = actor.cache.get(key)
    if cached is not None:
        return cached
    if isinstance(team, Team) and not team.is_sg:
        ids = frozenset({team.club_id}) if team.club_id is not None else frozenset()
    else:
        ids = frozenset(
            value
            for club_id, is_sg, sg_club_id in Team.objects.filter(
                pk=team_id
            ).values_list("club_id", "is_sg", "sg_clubs__pk")
            for value in (sg_club_id if is_sg else club_id,)
            if value is not None
        )
    actor.cache[key] = ids
    return ids


def officiating_team(game: Any) -> Optional[int]:
    """The id of the team that officiates a game."""
    return game.officials_id if isinstance(game, Gameinfo) else None


def club_league_ids(actor: Actor, club_id: int) -> FrozenSet[int]:
    """The current leagues of every team of a club (D32), cached per request.

    Each team contributes the leagues of the newest season it appears in, the
    same current-season rule ``current_league_ids`` applies to one team; the
    clubs of one request never cause a query per team.
    """
    key = ("club_leagues", club_id)
    leagues = actor.cache.get(key)
    if leagues is None:
        rows = list(
            SeasonLeagueTeam.objects.filter(
                Q(teams__club_id=club_id)
                | Q(teams__is_sg=True, teams__sg_clubs__pk=club_id)
            )
            .distinct()
            .values_list("teams__pk", "season__slug", "league_id")
        )
        newest_by_team: dict = {}
        for team_id, slug, _league_id in rows:
            if slug > newest_by_team.get(team_id, ""):
                newest_by_team[team_id] = slug
        leagues = frozenset(
            league_id
            for team_id, slug, league_id in rows
            if slug == newest_by_team[team_id]
        )
        actor.cache[key] = leagues
    return leagues


def current_leagues(actor: Actor, team_id: int) -> FrozenSet[int]:
    """A team's current leagues (D32), looked up once per request."""
    key = ("current_leagues", team_id)
    leagues = actor.cache.get(key)
    if leagues is None:
        leagues = current_league_ids(team_id)
        actor.cache[key] = leagues
    return leagues


def league_ids_of(actor: Actor, obj: Any, league: Any = None) -> FrozenSet[int]:
    """The leagues an object belongs to, narrowed by an explicit ``league``.

    A gameday has one league; a game takes its gameday's; a team has its current
    leagues (D32); an object of an unknown kind has none. The object decides: an
    explicit ``league`` that is not among the object's leagues leaves nothing, so
    an active league taken from a URL or session can never widen a grant to
    another league's object (D19). Only when there is no object at all (creating
    a gameday) does the explicit ``league`` stand for itself.
    """
    if obj is None:
        return frozenset() if league is None else frozenset({pk(league)})
    if isinstance(obj, League):
        own = frozenset({obj.pk})
    elif gameday_of(obj) is not None:
        own = frozenset({gameday_of(obj).league_id})
    elif isinstance(obj, Team):
        own = current_leagues(actor, obj.pk)
    elif isinstance(obj, Club):
        own = club_league_ids(actor, obj.pk)
    elif isinstance(obj, ScheduleTemplate):
        own = template_league_ids(actor, obj)
    else:
        own = frozenset()
    return own if league is None else own & {pk(league)}


def template_league_ids(actor: Actor, template: ScheduleTemplate) -> FrozenSet[int]:
    """The leagues whose admins hold a template's ``template.share`` (D39).

    A private template belongs to its own league (none without one); an
    association template to every league whose current season has a team of
    that association (one query per association and request); a global one to
    no league, so only a platform grant (``SYSTEM_ADMIN``) reaches it.
    """
    if template.sharing == ScheduleTemplate.SHARING_GLOBAL:
        return frozenset()
    if template.sharing == ScheduleTemplate.SHARING_ASSOCIATION:
        key = ("association_leagues", template.association_id)
        leagues = actor.cache.get(key)
        if leagues is None:
            leagues = association_league_ids(template.association_id)
            actor.cache[key] = leagues
        return leagues
    return (
        frozenset() if template.league_id is None else frozenset({template.league_id})
    )


def association_owned_league_ids(actor: Actor, association_id: int) -> FrozenSet[int]:
    """Leagues owned by an association (``League.association``), cached per request."""
    key = ("association_owned_league_ids", int(association_id))
    ids = actor.cache.get(key)
    if ids is None:
        ids = frozenset(
            League.objects.filter(association_id=association_id).values_list(
                "pk", flat=True
            )
        )
        actor.cache[key] = ids
    return ids


def association_parent_id(actor: Actor, association_id: int) -> Optional[int]:
    """The association's parent id, cached per request."""
    key = ("association_parent_id", int(association_id))
    if key not in actor.cache:
        actor.cache[key] = (
            Association.objects.filter(pk=association_id)
            .values_list("parent_id", flat=True)
            .first()
        )
    return actor.cache[key]


def association_member_club_ids(actor: Actor, association_id: int) -> FrozenSet[int]:
    """Clubs belonging to an association, cached per request."""
    key = ("association_member_club_ids", int(association_id))
    ids = actor.cache.get(key)
    if ids is None:
        ids = frozenset(
            Club.objects.filter(association_id=association_id).values_list(
                "pk", flat=True
            )
        )
        actor.cache[key] = ids
    return ids


def association_member_team_ids(actor: Actor, association_id: int) -> FrozenSet[int]:
    """Teams of the association's clubs (including SG co-owned teams), cached per request."""
    key = ("association_member_team_ids", int(association_id))
    ids = actor.cache.get(key)
    if ids is None:
        ids = frozenset(
            Team.objects.filter(
                Q(club__association_id=association_id)
                | Q(sg_clubs__association_id=association_id)
            )
            .distinct()
            .values_list("pk", flat=True)
        )
        actor.cache[key] = ids
    return ids


def is_author(actor: Actor, obj: Any) -> bool:
    """The actor created the gameday (D36); for a game, its gameday."""
    gameday = gameday_of(obj)
    return (
        gameday is not None
        and actor.user_id is not None
        and gameday.author_id == actor.user_id
    )


def is_signed_up_official(actor: Actor, game: Any) -> bool:
    """The actor's official signed up for the game's gameday (D30), in time (D43),
    with a licence valid on that day (D47).

    A signup counts only if it was created on or before the gameday's date and the
    official holds an F1-F4 licence valid on the gameday's date, by the window of
    ``officials.service.license_validity`` (the rule the game officials' licence
    check uses). A ``GameOfficial`` row or a name claim gives nothing. Takes a
    game or a gameday. One query: the licence is part of the signup lookup.
    """
    gameday = gameday_of(game)
    from access.policy import linked_official_id  # R2-2: Official.user, flag-gated

    official_id = actor.official_id or linked_official_id(actor)
    if gameday is None or official_id is None:
        return False
    key = ("signed_up", gameday.pk)
    signed_up = actor.cache.get(key)
    if signed_up is None:
        # An aware upper bound at the end of the gameday's local day, not
        # `created_at__date`, which needs MySQL's timezone tables.
        end_of_day = timezone.make_aware(
            datetime.datetime.combine(
                gameday.date + datetime.timedelta(days=1), datetime.time.min
            )
        )
        licensed = OfficialLicenseHistory.objects.filter(
            _LICENCE_LEVEL,
            official_id=OuterRef("official_id"),
            created_at__lte=gameday.date,
            created_at__gt=validity_lower_bound(gameday.date),
        )
        signed_up = (
            OfficialGamedaySignup.objects.filter(
                gameday_id=gameday.pk,
                official_id=official_id,
                created_at__lt=end_of_day,
            )
            .filter(Exists(licensed))
            .exists()
        )
        actor.cache[key] = signed_up
    return signed_up


def is_completed(game: Any) -> bool:
    """The game is ``beendet``: ``game.score`` is then the league admin's (D46)."""
    # the status is free text: compare as the write guards do (``gamedays.api.write_guards``)
    return (
        isinstance(game, Gameinfo)
        and (game.status or "").strip().lower() == Gameinfo.STATUS_COMPLETED
    )


def teams_playing(actor: Actor, game: Any) -> FrozenSet[int]:
    """The teams playing in a game (``Gameresult`` rows), cached per request."""
    key = ("teams_playing", game.pk)
    teams = actor.cache.get(key)
    if teams is None:
        teams = frozenset(
            Gameresult.objects.filter(gameinfo_id=game.pk).values_list(
                "team_id", flat=True
            )
        )
        actor.cache[key] = teams
    return teams


def teams_on_gameday(actor: Actor, gameday: Gameday) -> FrozenSet[int]:
    """Every team with a game on the gameday: playing or officiating (D46).

    One query per gameday and request, whatever the number of grants.
    """
    key = ("teams_on_gameday", gameday.pk)
    teams = actor.cache.get(key)
    if teams is None:
        playing = Gameresult.objects.filter(gameinfo__gameday_id=gameday.pk)
        officiating = Gameinfo.objects.filter(gameday_id=gameday.pk)
        teams = frozenset(
            playing.values_list("team_id", flat=True).union(
                officiating.values_list("officials_id", flat=True)
            )
        )
        actor.cache[key] = teams
    return teams


def plays_on_gameday(actor: Actor, team_id: int, gameday: Gameday) -> bool:
    """The team has a game on the gameday (D46)."""
    return team_id in teams_on_gameday(actor, gameday)


def plays_in(actor: Actor, game: Any, team_id: int) -> bool:
    """The team plays in the game (a ``Gameresult`` row)."""
    key = ("plays_in", game.pk, team_id)
    plays = actor.cache.get(key)
    if plays is None:
        plays = Gameresult.objects.filter(gameinfo_id=game.pk, team_id=team_id).exists()
        actor.cache[key] = plays
    return plays
