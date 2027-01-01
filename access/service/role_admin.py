"""Role index search and per-user grant options (F5 follow-ups).

Split out of ``access.service.roles`` to keep that module inside the source
size budget. Every function asks the rules in ``roles``/``core.authz``; nothing
here widens what an actor may do.
"""

from typing import List, Set, Tuple

from django.contrib.auth import get_user_model
from django.db.models import Exists, OuterRef, Q
from django.utils.translation import gettext as _

from access.models import Grant
from access.service import roles
from core.authz import Actor
from gamedays.models import Association, Club, League, Team


def search_teams(actor: Actor, query: str, limit: int = 20) -> List[Team]:
    """Teams matching ``query`` (name or description) that the actor's
    ``people.manage`` reaches.

    Used by the role index search for every role manager: one candidates
    query, the batched current-season lookups (``roles.prime_team_leagues``:
    two queries for any number of teams) and the in-memory reach check. Teams
    outside every current season are dropped (their role page would refuse).
    """
    needle = (query or "").strip()
    if not needle:
        return []
    candidates = list(
        Team.objects.filter(
            Q(name__icontains=needle) | Q(description__icontains=needle)
        ).order_by("name")[:200]
    )
    if not candidates:
        return []
    roles.prime_team_leagues(actor.cache, [team.pk for team in candidates])
    reached = [team for team in candidates if roles.reaches_team(actor, team.pk)]
    return reached[:limit]


def _reachable_scope_ids(actor: Actor) -> Tuple[Set[int], Set[int], Set[int]]:
    """``(league ids, team ids, club ids)`` in which the actor's
    ``people.manage`` can reach grants (F5 follow-up: search and user page for
    scoped managers)."""
    cached = actor.cache.get("reachable_scope_ids")
    if cached is not None:
        return cached
    _everywhere, league_ids, team_ids, club_ids = roles._people_leagues(actor)
    leagues = set(league_ids)
    teams = set(team_ids)
    clubs = set(club_ids)
    for league in League.objects.filter(pk__in=leagues):
        league_teams, league_clubs = roles._league_scope(league)
        teams.update(league_teams)
        clubs.update(league_clubs)
    if club_ids:
        teams.update(
            Team.objects.filter(
                Q(club_id__in=club_ids) | Q(is_sg=True, sg_clubs__pk__in=club_ids)
            ).values_list("pk", flat=True)
        )
    result = (leagues, teams, clubs)
    actor.cache["reachable_scope_ids"] = result
    return result


def search_clubs(actor: Actor, query: str, limit: int = 20) -> List[Club]:
    """Clubs matching ``query`` (name or display name) that the actor's
    ``people.manage`` reaches: every club for a ``SYSTEM_ADMIN``, otherwise
    the directly managed clubs and the clubs of the managed leagues' teams."""
    needle = (query or "").strip()
    if not needle:
        return []
    match = Q(name__icontains=needle) | Q(display_name__icontains=needle)
    if roles.manages_everywhere(actor):
        return list(Club.objects.filter(match).order_by("name")[:limit])
    _leagues, _teams, clubs = _reachable_scope_ids(actor)
    if not clubs:
        return []
    return list(Club.objects.filter(match, pk__in=clubs).order_by("name")[:limit])


def search_associations(actor: Actor, query: str, limit: int = 20) -> List[Association]:
    """Associations matching ``query`` (name or abbreviation) that the actor's
    ``people.manage`` reaches: every association for a ``SYSTEM_ADMIN``,
    otherwise those the actor holds association-scoped ``people.manage`` on."""
    needle = (query or "").strip()
    if not needle:
        return []
    match = Q(name__icontains=needle) | Q(abbr__icontains=needle)
    if roles.manages_everywhere(actor):
        return list(Association.objects.filter(match).order_by("name")[:limit])
    association_ids = roles.association_people_ids(actor)
    if not association_ids:
        return []
    return list(
        Association.objects.filter(match, pk__in=association_ids).order_by("name")[
            :limit
        ]
    )


def search_people(actor: Actor, query: str, limit: int = 20) -> List:
    """Active accounts matching ``query`` (username, e-mail or name) that the
    actor can manage grants for (F5 follow-up): every active account for a
    ``SYSTEM_ADMIN``; otherwise only accounts with at least one grant in a
    scope the actor's ``people.manage`` reaches."""
    needle = (query or "").strip()
    if not needle:
        return []
    matches = (
        Q(username__icontains=needle)
        | Q(email__icontains=needle)
        | Q(first_name__icontains=needle)
        | Q(last_name__icontains=needle)
    )
    accounts = get_user_model().objects.filter(is_active=True).filter(matches)
    if not roles.manages_everywhere(actor):
        leagues, teams, clubs = _reachable_scope_ids(actor)
        association_ids = roles.association_people_ids(actor)
        scope_filter = Q()
        if leagues:
            scope_filter |= Q(league_id__in=leagues)
        if teams:
            scope_filter |= Q(team_id__in=teams)
        if clubs:
            scope_filter |= Q(club_id__in=clubs)
        if association_ids:
            scope_filter |= Q(association_id__in=association_ids)
        if not scope_filter:
            return []
        accounts = accounts.filter(
            Exists(Grant.objects.filter(scope_filter, user=OuterRef("pk")))
        )
    return list(accounts.order_by("username")[:limit])


def scope_by_key(key: str):
    """Resolve ``"platform"``, ``"league:<id>"``, ``"team:<id>"``,
    ``"club:<id>"`` or ``"association:<id>"`` to the platform sentinel or the
    model instance (``None`` when unknown)."""
    kind, _sep, pk = (key or "").partition(":")
    if kind == "platform" and not pk:
        return "platform"
    if kind in ("league", "team", "club", "association") and pk.isdigit():
        model = {
            "league": League,
            "team": Team,
            "club": Club,
            "association": Association,
        }[kind]
        return model.objects.filter(pk=int(pk)).first()
    return None


def grant_catalog(actor: Actor) -> List[dict]:
    """The grant scope types and concrete scopes on the per-user access
    profile (F5 follow-up): league, team, club and platform as far as the
    actor's ``people.manage`` reaches.

    Returns ``[{"key", "label", "scopes": [{"key", "label"}, ...]}, ...]`` —
    no role options yet; ``scope_role_options()`` builds those for the one
    concrete scope selected in the form.
    """
    types: List[dict] = []
    if roles.manages_everywhere(actor):
        all_ids = list(Team.objects.values_list("pk", flat=True))
        roles.prime_team_leagues(actor.cache, all_ids)
        teams = [
            team
            for team in Team.objects.all().order_by("description", "name")
            if roles.reaches_team(actor, team.pk)
        ]
        clubs = list(Club.objects.order_by("name"))
        leagues = list(League.objects.order_by("name"))
        associations = list(Association.objects.order_by("name"))
    else:
        league_ids, team_ids, club_ids = _reachable_scope_ids(actor)
        leagues = list(League.objects.filter(pk__in=league_ids).order_by("name"))
        candidate_teams = list(
            Team.objects.filter(pk__in=team_ids).order_by("description", "name")
        )
        roles.prime_team_leagues(actor.cache, [t.pk for t in candidate_teams])
        teams = [t for t in candidate_teams if roles.reaches_team(actor, t.pk)]
        clubs = list(Club.objects.filter(pk__in=club_ids).order_by("name"))
        association_ids = roles.association_people_ids(actor)
        associations = (
            list(Association.objects.filter(pk__in=association_ids).order_by("name"))
            if association_ids
            else []
        )
    if leagues:
        types.append(
            {
                "key": "league",
                "label": _("access.grant.type_league"),
                "scopes": [
                    {"key": f"league:{lg.pk}", "label": lg.name} for lg in leagues
                ],
            }
        )
    if teams:
        types.append(
            {
                "key": "team",
                "label": _("access.grant.type_team"),
                "scopes": [
                    {"key": f"team:{team.pk}", "label": team.description or team.name}
                    for team in teams
                ],
            }
        )
    if clubs:
        types.append(
            {
                "key": "club",
                "label": _("access.grant.type_club"),
                "scopes": [
                    {"key": f"club:{club.pk}", "label": club.name} for club in clubs
                ],
            }
        )
    if associations:
        types.append(
            {
                "key": "association",
                "label": _("access.grant.type_association"),
                "scopes": [
                    {
                        "key": f"association:{association.pk}",
                        "label": f"{association.abbr} - {association.name}",
                    }
                    for association in associations
                ],
            }
        )
    if roles.manages_everywhere(actor) and roles.platform_options(actor):
        types.append(
            {
                "key": "platform",
                "label": _("access.grant.type_platform"),
                "scopes": [
                    {"key": "platform", "label": _("access.grant.scope_platform")}
                ],
            }
        )
    return types


def scope_role_groups(actor: Actor, scope_key: str) -> Tuple[List, List]:
    """``(presets, single_actions)`` the actor may grant in the concrete
    scope ``scope_key`` (the "Erweitert: ein einzelnes Recht" group)."""
    if scope_key == "platform":
        return roles.platform_options(actor), []
    scope = scope_by_key(scope_key)
    if scope is None or scope == "platform":
        return [], []
    return roles.options(actor, scope)


def scope_role_options(actor: Actor, scope_key: str) -> List:
    """The roles the actor may grant in the concrete scope ``scope_key``."""
    presets, actions = scope_role_groups(actor, scope_key)
    return list(presets) + list(actions)
