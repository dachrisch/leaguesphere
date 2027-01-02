"""Scope queries shared by the role pages and the association RBAC helpers.

Split out of ``access.service.roles`` to keep that module inside the source
size budget. Nothing here widens what an actor may do; every check reads the
actor's cached grants (``access.policy.grants_for``).
"""

from collections import defaultdict
from typing import Dict, FrozenSet, List, Set, Tuple

from access import actions as catalogue
from access.models import Grant
from django.db.models import Q
from access.policy import grants_for
from access.predicates import current_leagues
from core.authz import Actor
from gamedays.models import Association, League, SeasonLeagueTeam, Team
from gamedays.service.season import current_season, teams_for

PEOPLE = "people.manage"


def association_people_ids(actor: Actor) -> Set[int]:
    """Association ids where the actor holds ``people.manage``."""
    return {
        h.association_id
        for h in grants_for(actor)
        if PEOPLE in h.actions and h.scope == catalogue.ASSOCIATION
    }


def reaches_association(actor: Actor, association_id: int) -> bool:
    """May the actor's ``people.manage`` act on this association?"""
    return any(
        PEOPLE in h.actions
        and (
            h.scope == catalogue.PLATFORM
            or (h.scope == catalogue.ASSOCIATION and h.association_id == association_id)
        )
        for h in grants_for(actor)
    )


def active_association_holders(association_id: int) -> Set[int]:
    """Pks of the active ``people.manage`` grants of an association."""
    return set(
        Grant.objects.filter(association_id=association_id, user__is_active=True)
        .filter(Q(preset__in=catalogue.PRESETS_WITH_PEOPLE) | Q(action=PEOPLE))
        .values_list("pk", flat=True)
    )


def managed_associations(actor: Actor) -> List[Association]:
    """The associations whose roles the actor may manage, by name.

    Every association for a platform ``people.manage`` holder (``SYSTEM_ADMIN``),
    otherwise those the actor holds association-scoped ``people.manage`` on.
    """
    held = [h for h in grants_for(actor) if PEOPLE in h.actions]
    if any(h.scope == catalogue.PLATFORM for h in held):
        return list(Association.objects.order_by("name"))
    association_ids = {
        h.association_id for h in held if h.scope == catalogue.ASSOCIATION
    }
    if not association_ids:
        return []
    return list(Association.objects.filter(pk__in=association_ids).order_by("name"))


def team_leagues(actor: Actor, team_id: int) -> FrozenSet[int]:
    """The leagues ``L`` with the team in SLT(L, current season of L) (D10), among
    its current leagues (D32). Cached per request; two queries at most."""
    key = ("current_season_leagues", team_id)
    found = actor.cache.get(key)
    if found is None:
        found = _team_leagues(current_leagues(actor, team_id), team_id)
        actor.cache[key] = found
    return found


def _team_leagues(leagues: FrozenSet[int], team_id: int) -> FrozenSet[int]:
    """The leagues among ``leagues`` whose current season (D10, D52:
    ``gamedays.service.season.current_season``) lists the team: two queries
    per league (a team is current in one league, rarely two)."""
    return frozenset(
        league_id for league_id in leagues if _in_current_season(league_id, team_id)
    )


def _in_current_season(league_id: int, team_id: int) -> bool:
    season = current_season(league_id)
    return season is not None and (
        teams_for(league_id, season).filter(pk=team_id).exists()
    )


def prime_team_leagues(cache: dict, team_ids) -> None:
    """Fill ``cache`` with the current leagues (D32) and the current-season
    leagues (D10) of many teams at once: two queries for any number of teams,
    where ``current_leagues``/``team_leagues`` would cost two or three each.

    The rules are ``gamedays.service.season.current_league_ids`` and
    ``current_season`` (D52), applied to rows loaded together: a team's
    current leagues are those of the newest season it appears in; a league's
    current season is its newest season with an SLT row.
    """
    team_ids = {t for t in team_ids if ("current_season_leagues", t) not in cache}
    if not team_ids:
        return
    rows = list(
        SeasonLeagueTeam.teams.through.objects.filter(team_id__in=team_ids).values_list(
            "team_id", "seasonleagueteam__league_id", "seasonleagueteam__season__slug"
        )
    )
    newest_of_team: Dict[int, str] = {}
    for team_id, _league, slug in rows:
        newest_of_team[team_id] = max(newest_of_team.get(team_id, slug), slug)
    current = {
        t: frozenset(
            lg for tm, lg, slug in rows if tm == t and slug == newest_of_team[t]
        )
        for t in team_ids
        if t in newest_of_team
    }
    leagues = set().union(*current.values()) if current else set()
    newest_of_league: Dict[int, str] = {}
    for league_id, slug in SeasonLeagueTeam.objects.filter(
        league_id__in=leagues
    ).values_list("league_id", "season__slug"):
        newest_of_league[league_id] = max(newest_of_league.get(league_id, slug), slug)
    listed = set(rows)
    for team_id in team_ids:
        mine = current.get(team_id, frozenset())
        cache[("current_leagues", team_id)] = mine
        cache[("current_season_leagues", team_id)] = frozenset(
            lg for lg in mine if (team_id, lg, newest_of_league.get(lg)) in listed
        )


def holder_counts(team_ids) -> Dict[int, int]:
    """How many people hold a role on each team, by team pk (UI review #3146,
    LOW 17): distinct active accounts with a grant scoped to the team.

    One query for any number of teams. A person with several roles counts
    once, a team account counts as the one shared login it is (D42), and an
    inactive account is not a holder. League grants are not team roles; the
    team page lists them separately.
    """
    team_ids = list(team_ids)
    if not team_ids:
        return {}
    counts: Dict[int, int] = defaultdict(int)
    for team_id, _user_id in (
        Grant.objects.filter(team_id__in=team_ids, user__is_active=True)
        .values_list("team_id", "user_id")
        .distinct()
    ):
        counts[team_id] += 1
    return dict(counts)


def teams_of(league: League) -> List[Team]:
    """The teams in SLT(league, its current season) (D10, D52) whose current
    league (D32) includes it, by name: the teams the league's admins staff.
    Three queries: the season, the teams, their SLT rows."""
    season = current_season(league)
    if season is None:
        return []
    teams = list(teams_for(league, season).select_related("club").order_by("name"))
    newest: Dict[int, str] = {}
    leagues: Dict[Tuple[int, str], Set[int]] = defaultdict(set)
    for team_id, slug, league_id in SeasonLeagueTeam.teams.through.objects.filter(
        team_id__in=[t.pk for t in teams]
    ).values_list(
        "team_id", "seasonleagueteam__season__slug", "seasonleagueteam__league_id"
    ):
        newest[team_id] = max(newest.get(team_id, slug), slug)
        leagues[(team_id, slug)].add(league_id)
    # the D32 rule of gamedays.service.season.current_league_ids, over rows
    # already loaded (one query for every team, not one per team)
    return [t for t in teams if league.pk in leagues[(t.pk, newest[t.pk])]]


def league_scope(league: League) -> Tuple[List[int], Set[int]]:
    """The team pks and club pks of a league's current season (incl. SG clubs)."""
    teams = teams_of(league)
    team_ids = [t.pk for t in teams]
    club_ids = {t.club_id for t in teams if t.club_id}
    sg_ids = [t.pk for t in teams if t.is_sg]
    if sg_ids:
        through = Team._meta.get_field("sg_clubs").remote_field.through
        club_ids |= set(
            through.objects.filter(team_id__in=sg_ids).values_list("club_id", flat=True)
        )
    return team_ids, club_ids
