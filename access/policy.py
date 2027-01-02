"""The kernel: ``can()`` over grants, actions and predicates (R1-3).

One function decides for API, HTML views, admin and frontend guards. Rules match
each grant's scope against the object (D19): a team manager of X is denied on Y
in the same league. Grants load in one query per request (cached on the actor).

Order in ``can()``: public read, deny anonymous, grants (``SYSTEM_ADMIN`` is a
``sys`` grant holding every action), then the derived rights: the signed-up
referee (D30, D43) and the gameday's author (D36).

Notes: the current-league check (D32) of a team grant runs only when the caller
names a ``league``; R66's "current season" test uses the newest season the team
appears in. ``passcheck.read`` on a team object is not granted to team grants
(only on the games a team officiates, D35); R3-5 decides own-team reads.

Query budget: the grants query (once per request, none for an anonymous or
Moodle-only actor), plus single cached lookups only when a rule needs one fact:
a signup, a team's current leagues (D32), whether a team plays in a game.
"""

from dataclasses import dataclass
from typing import Any, FrozenSet, Optional, Tuple

from django.conf import settings
from django.contrib.auth import get_user_model

from access import actions as catalogue
from access import predicates
from core.authz import Actor, Scopes
from gamedays.models import Association, Club, Gameday, Gameinfo, League, Team

GAME_ACTIONS = frozenset(
    {"game.score", "game.assign_officials", "passcheck.run", "passcheck.read"}
)
TEAM_OBJECT_ACTIONS = frozenset(
    {
        "roster.read",
        "roster.edit",
        "transfer.approve",
        "people.manage",
        "flagfun.register",
    }
)
# Actions a club-scoped grant reaches on a team the club owns or co-owns in
# an SG (on top of the Club object itself).
CLUB_TEAM_ACTIONS = TEAM_OBJECT_ACTIONS | frozenset(
    {"officials.read_unmasked", "passcheck.read", "passcheck.run"}
)
# Referees signed up for the gameday (D30). `game.assign_officials` is theirs
# too: the scorecard writes the crew on "Spiel starten".
REFEREE_ACTIONS = frozenset(
    {
        "game.score",
        "game.assign_officials",
        "passcheck.run",
        "passcheck.read",
        "officials.read_unmasked",
    }
)
# Who may still score a `beendet` game (D46), the only way to correct it.
COMPLETED_GAME_SCORERS = frozenset({"SYSTEM_ADMIN", "LEAGUE_ADMIN"})
# The author keeps these on the gameday they created, and nothing else (D36).
AUTHOR_ACTIONS = frozenset({"gameday.edit", "gameday.read_draft"})
# Public reads and the predicate that makes the object public.
PUBLIC_READS = {
    # a gameday, or a game of one: never a draft's
    "gameday.read": lambda obj: predicates.gameday_of(obj) is None
    or predicates.gameday_of(obj).status != Gameday.STATUS_DRAFT,
    "standings.read": lambda obj: True,
}


@dataclass(frozen=True)
class Held:
    """One grant, expanded: what it holds and where."""

    actions: FrozenSet[str]
    league_id: Optional[int]
    team_id: Optional[int]
    preset: Optional[str]
    club_id: Optional[int] = None
    association_id: Optional[int] = None

    @property
    def scope(self) -> str:
        return catalogue.scope_type_of(
            self.league_id, self.team_id, self.club_id, self.association_id
        )


def grants_for(actor: Actor) -> Tuple[Held, ...]:
    """The actor's stored grants: one query, cached on the actor.

    ``REFEREE`` and ``PLAYER`` are derived, never stored (D11): ``REFEREE`` from
    ``actor.official_id`` and, with ``AUTHZ_OFFICIAL_LINK`` on, from
    ``Official.user``; ``PLAYER`` from ``Person.user`` (R2-2). The links load in
    the same query and are cached with the grants (see ``derived_roles``).
    """
    held = actor.cache.get("grants")
    if held is None:
        held, _links = _load(actor)
    return held


def _identity_links(actor: Actor) -> Tuple[Optional[int], Optional[int]]:
    """``(linked official id, linked person id)``, loaded with the grants."""
    links = actor.cache.get("identity_links")
    if links is None:
        _held, links = _load(actor)
    return links


def _load(actor: Actor) -> Tuple[Tuple[Held, ...], Tuple[Optional[int], ...]]:
    """Load and cache the grants and the identity links: one query, none for an
    actor without a user. Returns what it computed (``_NoCache`` keeps nothing)."""
    held, links = (), (None, None)
    if actor.user_id is not None and settings.AUTHZ_OFFICIAL_LINK:
        held, links = _grants_and_links(actor)
    elif actor.user_id is not None:
        from access.models import Grant

        rows = (
            Grant.objects.filter(user_id=actor.user_id)
            .order_by("pk")
            .values_list(
                "preset", "action", "league_id", "team_id", "club_id", "association_id"
            )
        )
        held = tuple(
            Held(catalogue.actions_of(p, a), lg, tm, p, cl, assoc)
            for p, a, lg, tm, cl, assoc in rows
        )
    actor.cache["grants"] = held
    actor.cache["identity_links"] = links
    return held, links


def _grants_and_links(actor: Actor):
    """The grants plus the user's ``Official.user``/``Person.user`` links: one
    query from the user (left joins), so a user without grants still gets a row."""
    rows = (
        get_user_model()
        .objects.filter(pk=actor.user_id)
        .order_by("grants__pk")
        .values_list(
            "official__pk",
            "person__pk",
            "grants__preset",
            "grants__action",
            "grants__league_id",
            "grants__team_id",
            "grants__club_id",
            "grants__association_id",
        )
    )
    held, official_id, person_id = [], None, None
    for official_id, person_id, p, a, lg, tm, cl, assoc in rows:
        if p is not None or a is not None:
            held.append(Held(catalogue.actions_of(p, a), lg, tm, p, cl, assoc))
    return tuple(held), (official_id, person_id)


def linked_official_id(actor: Actor) -> Optional[int]:
    """The official linked to the actor's user (``Official.user``), if the link
    flag is on; loaded with the grants, no query of its own."""
    return _identity_links(actor)[0]


def derived_roles(actor: Actor) -> FrozenSet[str]:
    """``REFEREE`` and ``PLAYER`` as derived from the actor (D11). ``PLAYER``
    grants no action yet (R3-5 decides own-roster reads). Both links follow
    ``AUTHZ_OFFICIAL_LINK``."""
    official_id, person_id = _identity_links(actor)
    roles = set()
    if actor.official_id is not None or official_id is not None:
        roles.add("REFEREE")
    if person_id is not None:
        roles.add("PLAYER")
    return frozenset(roles)


def _team_rule(
    actor: Actor, action: str, team_id: int, obj: Any, league_ids: FrozenSet[int]
) -> bool:
    """Does a team-scoped grant of ``team_id`` reach ``obj`` for ``action``?"""
    if action in GAME_ACTIONS and isinstance(obj, Gameinfo):
        # The officiating team, in any league: a team may officiate in a youth
        # league (D27). Scoring is also open to every team with a game on that
        # gameday (D46: teams swap games at the field); the rest of the game
        # actions stay with the officiating team.
        return predicates.officiating_team(obj) == team_id or (
            action == "game.score"
            and predicates.plays_on_gameday(actor, team_id, obj.gameday)
        )
    if action == "officials.read_unmasked" and isinstance(obj, Gameinfo):
        return predicates.officiating_team(obj) == team_id or predicates.plays_in(
            actor, obj, team_id
        )
    if action == "officials.read_unmasked" and isinstance(obj, Gameday):
        # the gameday's signed-up referees: every team with a game on it, playing
        # or officiating (D37, R3-7); one cached query per gameday
        return predicates.plays_on_gameday(actor, team_id, obj)
    if action in TEAM_OBJECT_ACTIONS and predicates.team_of(obj) == team_id:
        # Rights over a team apply only in its current league (D32).
        return not league_ids or bool(
            league_ids & predicates.current_leagues(actor, team_id)
        )
    if action == "officials.read_unmasked" and predicates.team_of(obj) == team_id:
        return True
    return False


def _club_rule(actor: Actor, action: str, club_id: int, obj: Any, league: Any) -> bool:
    """Does a club-scoped grant of ``club_id`` reach ``obj`` for ``action``?

    A club-scoped grant reaches the club itself and any team the club belongs
    to: its own ``Team.club`` teams and the SG teams it co-owns. On a team only
    roster/passcheck/role actions and ``officials.read_unmasked`` are widened
    this way; ``club.manage`` stays on the Club object itself.
    """
    team_id = predicates.team_of(obj)
    if team_id is not None:
        if action not in CLUB_TEAM_ACTIONS:
            return False
        if club_id not in predicates.team_club_ids(actor, team_id, obj):
            return False
    elif predicates.club_of(obj) != club_id:
        return False
    if league is None:
        return True
    explicit = {predicates.pk(league)}
    return bool(explicit & predicates.club_league_ids(actor, club_id))


def _association_rule(
    actor: Actor, action: str, association_id: int, obj: Any, league: Any
) -> bool:
    """Does an association-scoped grant of ``association_id`` reach ``obj``?

    The association itself matches; a direct child association matches only
    ``people.manage`` (parents appoint the child's admin, not its content).
    Owned leagues, clubs and member-club teams (including SG co-owned teams)
    match, as do gamedays and games of owned leagues or with a participating
    member-club team. Association-owned rows (e.g. Flag & Fun registrations)
    stay reachable for ``flagfun.manage``.
    """
    if isinstance(obj, Association):
        if obj.pk == association_id:
            return True
        return (
            action == "people.manage"
            and obj.parent_id is not None
            and obj.parent_id == association_id
        )
    if isinstance(obj, League):
        return obj.association_id == association_id
    if isinstance(obj, Club):
        return obj.association_id == association_id
    if isinstance(obj, Team):
        clubs = predicates.team_club_ids(actor, obj.pk, obj)
        return bool(
            clubs & predicates.association_member_club_ids(actor, association_id)
        )
    if isinstance(obj, Gameinfo):
        if obj.gameday.league_id in predicates.association_owned_league_ids(
            actor, association_id
        ):
            return True
        member_teams = predicates.association_member_team_ids(actor, association_id)
        if not member_teams:
            return False
        return predicates.officiating_team(obj) in member_teams or bool(
            predicates.teams_playing(actor, obj) & member_teams
        )
    if isinstance(obj, Gameday):
        if obj.league_id in predicates.association_owned_league_ids(
            actor, association_id
        ):
            return True
        member_teams = predicates.association_member_team_ids(actor, association_id)
        if not member_teams:
            return False
        return bool(predicates.teams_on_gameday(actor, obj) & member_teams)
    if obj is None:
        if league is None:
            return False
        league_id = predicates.pk(league)
        return league_id in predicates.association_owned_league_ids(
            actor, association_id
        )
    return (
        action == "flagfun.manage"
        and getattr(obj, "association_id", None) == association_id
    )


def _matches(actor: Actor, action: str, held: Held, obj: Any, league: Any) -> bool:
    if held.scope == catalogue.PLATFORM:
        return True
    if held.scope == catalogue.LEAGUE:
        return held.league_id in predicates.league_ids_of(actor, obj, league)
    if held.scope == catalogue.CLUB:
        return _club_rule(actor, action, held.club_id, obj, league)
    if held.scope == catalogue.ASSOCIATION:
        return _association_rule(actor, action, held.association_id, obj, league)
    explicit = frozenset() if league is None else frozenset({predicates.pk(league)})
    return _team_rule(actor, action, held.team_id, obj, explicit)


def _derived(actor: Actor, action: str, obj: Any) -> bool:
    if action in REFEREE_ACTIONS and predicates.is_signed_up_official(actor, obj):
        return True
    return action in AUTHOR_ACTIONS and predicates.is_author(actor, obj)


def can(actor: Actor, action: str, obj: Any = None, league: Any = None) -> bool:
    """May ``actor`` do ``action`` on ``obj`` (in ``league``)?

    Unknown actions raise ``KeyError``: every action asked must be in the
    catalogue (R67).
    """
    definition = catalogue.ACTIONS[action]
    if definition.public_read:
        if PUBLIC_READS[action](obj):
            return True
        # a draft: only those who may read drafts
        action = "gameday.read_draft"
    if actor.is_anonymous:
        return False
    # A finished game: only the league admin and the system admin score it (D46).
    locked = action == "game.score" and predicates.is_completed(obj)
    for held in grants_for(actor):
        if locked and held.preset not in COMPLETED_GAME_SCORERS:
            continue
        if action in held.actions and _matches(actor, action, held, obj, league):
            return True
    return not locked and _derived(actor, action, obj)


def scopes_for(actor: Actor, action: str) -> Scopes:
    """The leagues, clubs, teams and associations in which the actor holds
    ``action`` (for ``visible_to``)."""
    platform, leagues, teams, clubs, associations = (
        False,
        set(),
        set(),
        set(),
        set(),
    )
    for held in grants_for(actor):
        if action not in held.actions:
            continue
        if held.scope == catalogue.PLATFORM:
            platform = True
        elif held.scope == catalogue.LEAGUE:
            leagues.add(held.league_id)
        elif held.scope == catalogue.CLUB:
            clubs.add(held.club_id)
        elif held.scope == catalogue.ASSOCIATION:
            associations.add(held.association_id)
        else:
            teams.add(held.team_id)
    return Scopes(
        platform,
        frozenset(leagues),
        frozenset(teams),
        frozenset(clubs),
        frozenset(associations),
    )


# --- delegation (R66, D17) --------------------------------------------------


class DelegationError(PermissionError):
    """A grant or revoke the delegation rule refuses."""


def _covers(
    actor: Actor,
    held: Held,
    league_id: Optional[int],
    team_id: Optional[int],
    club_id: Optional[int] = None,
    association_id: Optional[int] = None,
    action: Optional[str] = None,
) -> bool:
    if held.scope == catalogue.PLATFORM:
        return True
    if held.scope == catalogue.LEAGUE:
        if team_id is not None:
            return held.league_id in predicates.current_leagues(actor, team_id)
        if club_id is not None:
            return held.league_id in predicates.club_league_ids(actor, club_id)
        return held.league_id == league_id
    if held.scope == catalogue.CLUB:
        if team_id is not None:
            return held.club_id in predicates.team_club_ids(actor, team_id)
        return club_id is not None and held.club_id == club_id
    if held.scope == catalogue.ASSOCIATION:
        if association_id is not None:
            if held.association_id == association_id:
                return True
            return (
                action == "people.manage"
                and predicates.association_parent_id(actor, association_id)
                == held.association_id
            )
        if league_id is not None:
            return league_id in predicates.association_owned_league_ids(
                actor, held.association_id
            )
        if club_id is not None:
            return club_id in predicates.association_member_club_ids(
                actor, held.association_id
            )
        if team_id is not None:
            return team_id in predicates.association_member_team_ids(
                actor, held.association_id
            )
        return False
    return team_id is not None and held.team_id == team_id


def _association_people_manage(
    actor: Actor,
    league_id: Optional[int],
    team_id: Optional[int],
    club_id: Optional[int],
    association_id: Optional[int],
) -> bool:
    """Does an association-scoped ``people.manage`` grant reach the target?

    Only these grantors get the R66 preset exception (R66, ADR 0031)."""
    return any(
        h.scope == catalogue.ASSOCIATION
        and "people.manage" in h.actions
        and _covers(
            actor,
            h,
            league_id,
            team_id,
            club_id,
            association_id,
            action="people.manage",
        )
        for h in grants_for(actor)
    )


def _holds(
    actor, action, league_id, team_id, club_id=None, association_id=None
) -> bool:
    return any(
        action in h.actions
        and _covers(
            actor, h, league_id, team_id, club_id, association_id, action=action
        )
        for h in grants_for(actor)
    )


def _holds_preset(
    actor: Actor,
    preset: str,
    league_id: Optional[int],
    club_id: Optional[int] = None,
    association_id: Optional[int] = None,
) -> bool:
    for h in grants_for(actor):
        if h.preset == "SYSTEM_ADMIN":
            return True
        if h.preset == preset and (
            (league_id is not None and h.league_id == league_id)
            or (club_id is not None and h.club_id == club_id)
            or (association_id is not None and h.association_id == association_id)
        ):
            return True
        if (
            h.scope == catalogue.ASSOCIATION
            and "people.manage" in h.actions
            and _covers(
                actor,
                h,
                league_id,
                None,
                club_id,
                association_id,
                action="people.manage",
            )
        ):
            return True
    return False


def check_grant(grantor: Actor, subject_id: int, grant) -> None:
    """Raise ``DelegationError`` unless ``grantor`` may create ``grant`` (R66).

    ``grant`` is an unsaved ``Grant`` with its keys derived. A grant needs every
    action in it plus ``people.manage`` in a covering scope; never to oneself;
    ``LEAGUE_ADMIN`` only from a ``SYSTEM_ADMIN``, that league's admin or an
    association people manager owning the league; ``ASSOCIATION_MANAGER`` from
    a system admin or an association people manager in reach; a team preset
    only for a team that currently plays in a league (D32). An association
    people manager may grant presets within reach without holding each action
    (R66 exception, ADR 0031).
    """
    league_id, team_id, club_id = grant.league_id, grant.team_id, grant.club_id
    association_id = grant.association_id
    if grantor.user_id is None or grantor.user_id == subject_id:
        raise DelegationError("nobody may grant to themselves")
    if grant.preset == "LEAGUE_ADMIN" and not _holds_preset(
        grantor, "LEAGUE_ADMIN", league_id
    ):
        raise DelegationError("a league admin is appointed by a system or league admin")
    if grant.preset == "ASSOCIATION_MANAGER" and not _holds_preset(
        grantor,
        "ASSOCIATION_MANAGER",
        None,
        association_id=association_id,
    ):
        raise DelegationError(
            "an association manager is appointed by a system admin or an "
            "association people manager in reach"
        )
    if not _holds(
        grantor, "people.manage", league_id, team_id, club_id, association_id
    ):
        raise DelegationError("people.manage is required in the scope")
    association_grantor = grant.preset is not None and _association_people_manage(
        grantor, league_id, team_id, club_id, association_id
    )
    if not association_grantor:
        for action in catalogue.actions_of(grant.preset, grant.action):
            if (
                grant.preset in catalogue.TEAM_PRESETS
                and action == "flagfun.register"
                and grant.action is None
            ):
                # A league or club admin appoints team managers without holding
                # this newer team-only action (it is deliberately not in
                # LEAGUE_ADMIN); the team manager preset carries it.
                continue
            if not _holds(grantor, action, league_id, team_id, club_id, association_id):
                raise DelegationError(f"the grantor does not hold {action} here")
    if grant.preset in catalogue.TEAM_PRESETS and not predicates.current_leagues(
        grantor, team_id
    ):
        raise DelegationError("the team is in no league's current season")


def check_revoke(grantor: Actor, grant) -> None:
    """Raise unless ``grantor`` may remove ``grant``: ``people.manage`` in its
    scope, and never the last holder of ``people.manage`` in a league, club or
    association."""
    if grantor.user_id is None:
        raise DelegationError("people.manage is required in the scope")
    if grant.preset == "ASSOCIATION_MANAGER" and not _holds_preset(
        grantor,
        "ASSOCIATION_MANAGER",
        None,
        association_id=grant.association_id,
    ):
        raise DelegationError(
            "an association manager is removed by a system admin or an "
            "association people manager in reach"
        )
    if not _holds(
        grantor,
        "people.manage",
        grant.league_id,
        grant.team_id,
        grant.club_id,
        grant.association_id,
    ):
        raise DelegationError("people.manage is required in the scope")
    if grant.preset == "LEAGUE_ADMIN" and not _holds_preset(
        grantor, "LEAGUE_ADMIN", grant.league_id
    ):
        raise DelegationError("a league admin is removed by a system or league admin")
    if "people.manage" in catalogue.actions_of(grant.preset, grant.action):
        from django.db.models import Q

        from access.models import Grant

        if grant.league_id is not None:
            others = (
                Grant.objects.filter(league_id=grant.league_id, user__is_active=True)
                .filter(Q(preset="LEAGUE_ADMIN") | Q(action="people.manage"))
                .exclude(pk=grant.pk)
            )
        elif grant.club_id is not None:
            others = (
                Grant.objects.filter(club_id=grant.club_id, user__is_active=True)
                .filter(Q(preset="CLUB_MANAGER") | Q(action="people.manage"))
                .exclude(pk=grant.pk)
            )
        elif grant.association_id is not None:
            others = (
                Grant.objects.filter(
                    association_id=grant.association_id, user__is_active=True
                )
                .filter(
                    Q(preset__in=catalogue.PRESETS_WITH_PEOPLE)
                    | Q(action="people.manage")
                )
                .exclude(pk=grant.pk)
            )
        else:
            others = None
        if others is not None and not others.exists():
            raise DelegationError("the last people.manage holder cannot be removed")


__all__ = [
    "DelegationError",
    "can",
    "check_grant",
    "check_revoke",
    "grants_for",
    "scopes_for",
]
