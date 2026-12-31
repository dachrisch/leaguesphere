"""Counts of the open requests that wait for the signed-in actor.

The "Anfragen" page and the header badge aggregate the three inboxes:
access requests (``access.service.requests``), open player transfers
(``roster.models.PlayerlistTransfer``) and open player change requests
(``roster.models.PassNumberChangeRequest``). Each count mirrors the inbox
decision: a row counts only where the actor may act on it.
"""

from dataclasses import dataclass

from core.authz import Actor, decide, scopes_for
from gamedays.models import Team
from gamedays.service.season import current_league_ids_by_team
from roster.models import PassNumberChangeRequest, Playerlist, PlayerlistTransfer

from access.service import requests as access_requests

CACHE_KEY = "request_counts"


@dataclass(frozen=True)
class RequestCounts:
    access: int = 0
    transfers: int = 0
    pass_numbers: int = 0

    @property
    def total(self) -> int:
        return self.access + self.transfers + self.pass_numbers


def _legacy(actor: Actor) -> bool:
    return bool(getattr(actor.user, "is_staff", False))


def _prime_current_leagues(actor: Actor, team_ids) -> None:
    missing = {
        team_id
        for team_id in team_ids
        if ("current_leagues", team_id) not in actor.cache
    }
    if not missing:
        return
    for team_id, leagues in current_league_ids_by_team(sorted(missing)).items():
        actor.cache[("current_leagues", team_id)] = leagues


def _prime_team_clubs(actor: Actor, team_ids) -> None:
    missing = {
        team_id for team_id in team_ids if ("team_club_ids", team_id) not in actor.cache
    }
    if not missing:
        return
    clubs = {team_id: set() for team_id in missing}
    rows = Team.objects.filter(pk__in=missing).values_list(
        "pk", "club_id", "is_sg", "sg_clubs__pk"
    )
    for team_id, club_id, is_sg, sg_club_id in rows:
        value = sg_club_id if is_sg else club_id
        if value is not None:
            clubs[team_id].add(value)
    for team_id, found in clubs.items():
        actor.cache[("team_club_ids", team_id)] = frozenset(found)


def _transfer_count(actor: Actor, legacy) -> int:
    scopes = scopes_for(actor, "transfer.approve")
    if not (
        scopes.platform
        or scopes.league_ids
        or scopes.team_ids
        or scopes.club_ids
        or legacy()
    ):
        return 0
    pairs = list(
        PlayerlistTransfer.objects.filter(status="pending").values_list(
            "current_team__team_id", "new_team_id"
        )
    )
    if not pairs:
        return 0
    team_ids = {team_id for pair in pairs for team_id in pair}
    _prime_current_leagues(actor, team_ids)
    if scopes.club_ids:
        _prime_team_clubs(actor, team_ids)
    allowed = {}

    def may(team_id) -> bool:
        if team_id not in allowed:
            allowed[team_id] = decide(
                actor, "transfer.approve", Team(pk=team_id), legacy=legacy
            )
        return allowed[team_id]

    return sum(1 for giving, receiving in pairs if may(receiving) or may(giving))


def _pass_number_count(actor: Actor, legacy) -> int:
    scopes = scopes_for(actor, "roster.edit")
    if not (scopes.platform or scopes.league_ids or legacy()):
        return 0
    player_ids = list(
        PassNumberChangeRequest.objects.filter(status="pending").values_list(
            "player_id", flat=True
        )
    )
    if not player_ids:
        return 0
    newest_team = {}
    for player_id, team_id in (
        Playerlist.objects.filter(player_id__in=player_ids)
        .order_by("player_id", "-pk")
        .values_list("player_id", "team_id")
    ):
        newest_team.setdefault(player_id, team_id)
    team_ids = set(newest_team.values())
    _prime_current_leagues(actor, team_ids)
    decided = {}

    def may(team_id) -> bool:
        if team_id is None:
            return False
        leagues = actor.cache.get(("current_leagues", team_id), frozenset())
        league = min(leagues) if leagues else None
        if league is None:
            return False
        if league not in decided:
            decided[league] = decide(actor, "roster.edit", None, league, legacy=legacy)
        return decided[league]

    return sum(1 for player_id in player_ids if may(newest_team.get(player_id)))


def counts(actor: Actor) -> RequestCounts:
    """The actor's open request counts, cached on the actor for this request."""
    cached = actor.cache.get(CACHE_KEY)
    if cached is not None:
        return cached
    if not actor.is_user:
        result = RequestCounts()
    else:
        legacy = lambda: _legacy(actor)  # noqa: E731
        result = RequestCounts(
            access=access_requests.inbox_count(actor),
            transfers=_transfer_count(actor, legacy),
            pass_numbers=_pass_number_count(actor, legacy),
        )
    actor.cache[CACHE_KEY] = result
    return result
