"""What the pass-check API decides on (R3-5, D35, D30).

The kernel decides ``passcheck.run``/``passcheck.read`` on a **game**: the
officiating team's TM and SCOREKEEPER on the games it officiates, a referee
signed up for the game's gameday, the game's league admin. A roster request
names a team and a gameday, not a game, so the decision object is the game of
that gameday in which the team, or a partner team (``TeamRelationship``),
plays and on which the actor holds the action; without such a game the first
of them, and without any game the team itself (its current leagues, D32).

The object is lazy: ``decide()`` loads it only where the ``rosters`` area is
live (*shadow* or *on*). With every area *off* nothing here runs, so the
request costs what it cost before.
"""

from django.db.models import Q
from django.utils.functional import SimpleLazyObject
from rest_framework.exceptions import NotAuthenticated
from rest_framework.permissions import IsAuthenticated

from core.authz import can
from gamedays.models import Gameday, Gameinfo, Team
from passcheck.models import TeamRelationship


def related_team_ids(team_id) -> set:
    """The team and its partner teams, in either direction: one query."""
    ids = {int(team_id)}
    rows = TeamRelationship.objects.filter(
        Q(team_id=team_id) | Q(additional_teams=team_id)
    ).values_list("team_id", "additional_teams")
    for main, additional in rows:
        ids.add(main)
        if additional is not None:
            ids.add(additional)
    return ids


def pick_game(actor, action, team_id, gameday_id, league=None):
    """The game a pass check of ``team_id`` on ``gameday_id`` is decided on."""
    games = list(
        Gameinfo.objects.select_related("gameday")
        .filter(
            gameday_id=gameday_id,
            gameresult__team_id__in=related_team_ids(team_id),
        )
        .distinct()
        .order_by("scheduled", "pk")
    )
    for game in games:
        if can(actor, action, game, league):
            return game
    if games:
        return games[0]
    # No game of the team that day: decide on the team itself, so only rights
    # over the team in its current leagues count (D32), never a gameday right
    # of another league's admin or of a referee signed up for that day.
    return Team.objects.get(pk=team_id)


def lazy_game(actor, action, team_id, gameday_id, league=None):
    return SimpleLazyObject(
        lambda: pick_game(actor, action, team_id, gameday_id, league)
    )


def lazy_team(team_id):
    return SimpleLazyObject(lambda: Team.objects.get(pk=team_id))


def lazy_gameday(gameday_id):
    return SimpleLazyObject(lambda: Gameday.objects.get(pk=gameday_id))


def require_user(request):
    """Today's gate in front of every legacy answer: a signed-in Django user.

    A Moodle-only referee (an official actor, D16) passes the view's
    permission so the kernel can decide for them; wherever today's rule
    answers instead, they get today's 401.
    """
    if not (request.user and request.user.is_authenticated):
        raise NotAuthenticated()


# The legacy permission of every pass-check route: ``IsAuthenticated``.
LEGACY_PERMISSION = IsAuthenticated
