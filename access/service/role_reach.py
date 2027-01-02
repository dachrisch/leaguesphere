"""Where an actor's ``people.manage`` reaches (R66; role pages and search)."""

from typing import Set, Tuple

from django.db.models import Q

from access import actions as catalogue
from access.policy import grants_for
from access.predicates import club_league_ids, team_club_ids
from access.service.role_queries import association_people_ids, team_leagues
from core.authz import Actor
from gamedays.models import Club

PEOPLE = "people.manage"


def _people_leagues(actor: Actor) -> Tuple[bool, Set[int], Set[int], Set[int]]:
    """``(everywhere, league ids, team ids, club ids)`` where the actor holds
    people.manage."""
    everywhere, leagues, teams, clubs = False, set(), set(), set()
    for held in grants_for(actor):
        if PEOPLE not in held.actions:
            continue
        if held.scope == catalogue.PLATFORM:
            everywhere = True
        elif held.scope == catalogue.LEAGUE:
            leagues.add(held.league_id)
        elif held.scope == catalogue.CLUB:
            clubs.add(held.club_id)
        else:
            teams.add(held.team_id)
    return everywhere, leagues, teams, clubs


def _people_association_club_ids(actor: Actor) -> Set[int]:
    """Clubs of associations where the actor holds ``people.manage``.

    One query, cached per request; never touches child associations' clubs.
    """
    association_ids = association_people_ids(actor)
    if not association_ids:
        return set()
    key = ("people_association_club_ids", frozenset(association_ids))
    clubs = actor.cache.get(key)
    if clubs is None:
        clubs = set(
            Club.objects.filter(association_id__in=association_ids).values_list(
                "pk", flat=True
            )
        )
        actor.cache[key] = clubs
    return clubs


def reaches_team(actor: Actor, team_id: int) -> bool:
    """May the actor's ``people.manage`` act on this team under R66's season rule?

    A club-scoped ``people.manage`` reaches the club's own teams and the SG
    teams the club co-owns; an association-scoped one reaches member-club
    teams (including SG teams those clubs co-own), never a child association's.
    """
    everywhere, leagues, teams, clubs = _people_leagues(actor)
    association_clubs = _people_association_club_ids(actor)
    if not (everywhere or leagues or team_id in teams or clubs or association_clubs):
        return False  # no people.manage that could reach it: no query
    current = team_leagues(actor, team_id)
    if not current:
        return False
    if everywhere or team_id in teams or bool(current & leagues):
        return True
    team_clubs = team_club_ids(actor, team_id)
    if clubs and (team_clubs & clubs):
        return True
    return bool(association_clubs and (team_clubs & association_clubs))


def reaches_club(actor: Actor, club_id: int) -> bool:
    """May the actor's ``people.manage`` act on this club under R66?"""
    everywhere, leagues, _teams, clubs = _people_leagues(actor)
    if club_id in clubs:
        return True
    if club_id in _people_association_club_ids(actor):
        return True
    if not (everywhere or leagues):
        return False
    return everywhere or bool(club_league_ids(actor, club_id) & leagues)
