"""Role-driven masking of official names on list pages (R3-7, R38).

A list page masks per game: ``officials.read_unmasked`` on the game decides
whether its officials' names show. One ``can()`` per game would cost a query
per game for a team manager (does the team play in it?) and per gameday for a
referee (D48: list paths use a join), so ``kernel_reveals`` answers the same
question for every game of a page with a bounded number of queries, whatever
the number of rows. A test compares it with ``can()`` game by game.

``can(actor, "officials.read_unmasked", game)`` allows:

- a ``sys`` grant (``OFFICIALS_COORDINATOR``, ``SYSTEM_ADMIN``: everywhere, D38);
- a league grant of the game's league (``LEAGUE_ADMIN``);
- an association grant reaching the game's owned league or a member club's
  team (``ASSOCIATION_ADMIN``/``ASSOCIATION_OFFICIALS`` via
  ``Scopes.association_ids``);
- a team grant of the officiating team or of a team playing in the game
  (``TEAM_MANAGER``: own team's games, D37);
- the referee signed up for the game's gameday in time with a licence valid on
  its date (X9, D30, D43, D47).

The rollout switch decides per league (``mode_for``): *off* shows the legacy
answer, *on* the kernel's, *shadow* the legacy one and hands every row's
comparison to the shadow recorder (``shadow_compare``), which logs one line per
disagreement and counts the decisions per league and request.
"""

import datetime
import logging
import re
from dataclasses import dataclass
from typing import Callable, Dict, FrozenSet, Hashable, Iterable, Optional, Sequence

from django.conf import settings
from django.utils import timezone

from core.authz import OFF, ON, SHADOW, Actor, mode_for, scopes_for, shadow_compare
from django.db.models import Q

from gamedays.models import Club, Gameday, Gameinfo, Gameresult, League, Team
from gamedays.service.season import current_league_ids_by_team
from officials.models import Official, OfficialGamedaySignup, OfficialLicenseHistory
from officials.service.license_validity import is_valid_on

ACTION = "officials.read_unmasked"

logger = logging.getLogger("authz.shadow")

# An F1-F4 licence level, as the kernel counts it (``access.predicates``).
_LICENCE_LEVEL = r"^F[1-4]([^0-9A-Za-z_]|$)"
_LICENCE_RE = re.compile(_LICENCE_LEVEL)


@dataclass(frozen=True)
class GameRef:
    """What masking needs of a game: ids and the gameday's date, no query."""

    game_id: int
    gameday_id: int
    gameday_date: datetime.date
    league_id: Optional[int]
    officiating_team_id: Optional[int]

    def as_game(self) -> Gameinfo:
        """An unsaved stand-in the shadow recorder can name and place."""
        gameday = Gameday(
            pk=self.gameday_id, league_id=self.league_id, date=self.gameday_date
        )
        return Gameinfo(
            pk=self.game_id, gameday=gameday, officials_id=self.officiating_team_id
        )


def _official_id(actor: Actor) -> Optional[int]:
    """The actor's official: the Moodle session's, else (with the link flag on)
    the one linked to the user, as the kernel reads it (D16, R2-2)."""
    if actor.official_id is not None:
        return actor.official_id
    if actor.user_id is None or not settings.AUTHZ_OFFICIAL_LINK:
        return None
    return (
        Official.objects.filter(user_id=actor.user_id)
        .values_list("pk", flat=True)
        .first()
    )


def _signed_up_gamedays(
    official_id: int, dates: Dict[int, datetime.date]
) -> FrozenSet[int]:
    """The gamedays the official signed up for in time (D43) with a licence
    valid on the gameday's date (D47): two queries."""
    signups = OfficialGamedaySignup.objects.filter(
        official_id=official_id, gameday_id__in=list(dates)
    ).values_list("gameday_id", "created_at")
    licences = [
        created
        for name, created in OfficialLicenseHistory.objects.filter(
            official_id=official_id, license__name__regex=_LICENCE_LEVEL
        ).values_list("license__name", "created_at")
        if _LICENCE_RE.match(name)
    ]
    signed = set()
    for gameday_id, created_at in signups:
        day = dates[gameday_id]
        end_of_day = timezone.make_aware(
            datetime.datetime.combine(
                day + datetime.timedelta(days=1), datetime.time.min
            )
        )
        if created_at < end_of_day and any(is_valid_on(c, day) for c in licences):
            signed.add(gameday_id)
    return frozenset(signed)


def _association_scope(
    actor: Actor, association_ids: FrozenSet[int]
) -> tuple[FrozenSet[int], FrozenSet[int]]:
    """Owned leagues and member-club teams of associations, cached per request."""
    key = ("association_scope", tuple(sorted(association_ids)))
    cached = actor.cache.get(key)
    if cached is None:
        ids = sorted(association_ids)
        leagues = frozenset(
            League.objects.filter(association_id__in=ids).values_list("pk", flat=True)
        )
        teams = frozenset(
            Team.objects.filter(
                Q(club__association_id__in=ids) | Q(sg_clubs__association_id__in=ids)
            )
            .distinct()
            .values_list("pk", flat=True)
        )
        cached = (leagues, teams)
        actor.cache[key] = cached
    return cached


def kernel_reveals(actor: Actor, games: Iterable[GameRef]) -> Dict[int, bool]:
    """``can(actor, ACTION, game)`` for every game, by joins.

    Queries: the grants (cached on the actor), one for the games the actor's
    teams play in, and for a referee the linked official and two for the
    signups: never one per game.
    """
    games = {game.game_id: game for game in games}
    if not games or actor.is_anonymous:
        return {game_id: False for game_id in games}
    scopes = scopes_for(actor, ACTION)
    if scopes.platform:
        return {game_id: True for game_id in games}
    teams = scopes.team_ids
    association_leagues = frozenset()
    association_teams = frozenset()
    if scopes.association_ids:
        association_leagues, association_teams = _association_scope(
            actor, scopes.association_ids
        )
    playing_teams = teams | association_teams
    playing = frozenset()
    if playing_teams:
        playing = frozenset(
            Gameresult.objects.filter(
                gameinfo_id__in=list(games), team_id__in=list(playing_teams)
            ).values_list("gameinfo_id", flat=True)
        )
    signed = frozenset()
    official_id = _official_id(actor)
    if official_id is not None:
        dates = {game.gameday_id: game.gameday_date for game in games.values()}
        signed = _signed_up_gamedays(official_id, dates)
    return {
        game_id: (
            game.league_id in scopes.league_ids
            or game.league_id in association_leagues
            or game.officiating_team_id in teams
            or game.officiating_team_id in association_teams
            or game_id in playing
            or game.gameday_id in signed
        )
        for game_id, game in games.items()
    }


def reveal_rows(
    actor: Actor,
    rows: Dict[Hashable, GameRef],
    legacy: Callable[[Hashable], bool],
) -> Dict[Hashable, bool]:
    """Unmask which rows? ``rows`` maps a row key to its game; ``legacy(key)``
    is today's answer for the row.

    Per league of the page the rollout mode decides: *off* answers with
    ``legacy``, *on* with ``kernel_reveals``, *shadow* with ``legacy`` and
    compares every row with the kernel. The kernel's queries run only when a
    league of the page is not *off*.
    """
    modes = {}
    for game in rows.values():
        if game.league_id not in modes:
            modes[game.league_id] = mode_for(actor, ACTION, None, game.league_id)
    kernel: Dict[int, bool] = {}
    if any(mode in (ON, SHADOW) for mode in modes.values()):
        try:
            kernel = kernel_reveals(
                actor,
                (game for game in rows.values() if modes[game.league_id] != OFF),
            )
        except Exception:
            # shadow must never break the page (as in decide()): legacy shows
            # and nothing is compared; a league that is *on* needs the answer
            if ON in modes.values():
                raise
            logger.exception("name masking shadow check failed action=%s", ACTION)
            modes = {league: OFF for league in modes}
    answer = {}
    for key, game in rows.items():
        mode = modes[game.league_id]
        if mode == ON:
            answer[key] = kernel[game.game_id]
            continue
        answer[key] = bool(legacy(key))
        if mode == SHADOW:
            shadow_compare(
                actor, ACTION, game.as_game(), None, answer[key], kernel[game.game_id]
            )
    return answer


_MODE_RANK = {OFF: 0, SHADOW: 1, ON: 2}


def _team_mode(modes: Dict[int, str], league_ids: FrozenSet[int]) -> str:
    """The strictest mode among a team's current leagues (OFF without one)."""
    if not league_ids:
        return OFF
    return min((modes[league_id] for league_id in league_ids), key=_MODE_RANK.get)


def kernel_reveals_teams(
    actor: Actor,
    teams: Sequence,
    leagues: Dict[int, FrozenSet[int]],
    sg_clubs_by_team: Optional[Dict[int, FrozenSet[int]]] = None,
) -> Dict[int, bool]:
    """``can(actor, ACTION, team)`` for many teams with flat queries.

    Mirrors ``access.policy._club_rule``: a club grant of
    ``officials.read_unmasked`` reaches the club's teams and the SG teams the
    club co-owns, a team grant its team, a league grant a team playing in that
    league in its newest season.
    """
    if actor.is_anonymous:
        return {team.pk: False for team in teams}
    scopes = scopes_for(actor, ACTION)
    if scopes.platform:
        return {team.pk: True for team in teams}
    sg_clubs_by_team = sg_clubs_by_team or {}
    association_club_ids = frozenset()
    if scopes.association_ids:
        association_club_ids = frozenset(
            Club.objects.filter(
                association_id__in=sorted(scopes.association_ids)
            ).values_list("pk", flat=True)
        )
    club_scope = scopes.club_ids | association_club_ids

    def club_ids_of(team):
        if team.is_sg:
            return sg_clubs_by_team.get(team.pk, frozenset())
        return frozenset({team.club_id}) if team.club_id is not None else frozenset()

    return {
        team.pk: (
            team.pk in scopes.team_ids
            or bool(club_ids_of(team) & club_scope)
            or bool(leagues.get(team.pk, frozenset()) & scopes.league_ids)
        )
        for team in teams
    }


def _sg_clubs_by_team(teams: Sequence) -> Optional[Dict[int, FrozenSet[int]]]:
    """SG team id -> member club ids, one query only when an SG is present."""
    sg_ids = [team.pk for team in teams if team.is_sg]
    if not sg_ids:
        return None
    mapping: Dict[int, set] = {team_id: set() for team_id in sg_ids}
    for team_id, club_id in Team.objects.filter(pk__in=sg_ids).values_list(
        "pk", "sg_clubs__pk"
    ):
        mapping.setdefault(team_id, set()).add(club_id)
    for clubs in mapping.values():
        clubs.discard(None)
    return {team_id: frozenset(clubs) for team_id, clubs in mapping.items()}


def reveal_teams(actor: Actor, teams: Sequence, legacy: Callable) -> Dict[int, bool]:
    """Unmask which teams' referee names? Same rollout shape as ``reveal_rows``.

    ``teams`` are Team rows (club pages); ``legacy(team)`` is today's answer.
    One query for the teams' current leagues, one for the rollout rows when a
    team has a league, and one for the grants only when the kernel answers.
    """
    teams = list(teams)
    if not teams or actor.is_anonymous:
        return {team.pk: False for team in teams}
    leagues = current_league_ids_by_team([team.pk for team in teams])
    # The policy/shadow lookup uses this per-request cache key; seeding it from
    # the one bulk query keeps the page flat and the shadow answer identical.
    for team in teams:
        actor.cache[("current_leagues", team.pk)] = leagues[team.pk]
    all_leagues = set().union(*leagues.values())
    modes = {
        league_id: mode_for(actor, ACTION, None, league_id) for league_id in all_leagues
    }
    team_modes = {team.pk: _team_mode(modes, leagues[team.pk]) for team in teams}
    kernel: Dict[int, bool] = {}
    if any(mode in (ON, SHADOW) for mode in team_modes.values()):
        try:
            kernel = kernel_reveals_teams(
                actor, teams, leagues, _sg_clubs_by_team(teams)
            )
        except Exception:
            if ON in team_modes.values():
                raise
            logger.exception("team name masking shadow check failed action=%s", ACTION)
            team_modes = {team.pk: OFF for team in teams}
    answer = {}
    for team in teams:
        mode = team_modes[team.pk]
        if mode == ON:
            answer[team.pk] = kernel[team.pk]
            continue
        answer[team.pk] = bool(legacy(team))
        if mode == SHADOW:
            shadow_compare(actor, ACTION, team, None, answer[team.pk], kernel[team.pk])
    return answer
