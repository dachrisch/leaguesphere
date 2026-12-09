"""``/api/me/leagues/`` and ``/api/me/permissions/`` (R1-6, R27, R54).

The single source for frontend guards: which leagues the actor belongs to (with
the presets held there and the teams it manages), and which actions it holds in
one league. Both read the actor's grants (one query, the kernel's cached
``grants_for``) and then one more query, a UNION of the leagues the grants or
the request name and every ``SeasonLeagueTeam`` row of the granted teams, so a
team grant counts in its current league only (D32). Two queries at most, for
any number of grants.

Membership comes from grants. The derived ``REFEREE`` (D11) holds rights per
signed-up gameday, not per league, so a Moodle-only referee belongs to no league
here. ``SYSTEM_ADMIN`` belongs to every league (D5).

Each response carries an ETag over its body, ``Cache-Control: private`` and
``Vary: Authorization, Cookie``; a matching ``If-None-Match`` is a 304.
"""

import hashlib
import json
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Dict, FrozenSet, Iterable, List, Optional, Set

from django.db.models import CharField, IntegerField, Q, Value
from drf_spectacular.utils import OpenApiParameter, extend_schema
from knox.auth import TokenAuthentication
from rest_framework.authentication import SessionAuthentication
from rest_framework.exceptions import NotFound
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from access import actions as catalogue
from access.api.serializers import MeLeagueSerializer, MePermissionsSerializer
from access.authentication import OfficialSessionAuthentication
from access.policy import Held, grants_for
from core.authz.drf import bound
from gamedays.models import League, SeasonLeagueTeam


@dataclass
class _League:
    slug: str
    name: str


@dataclass
class _Team:
    name: str = ""
    seasons: Dict[str, Set[int]] = field(default_factory=lambda: defaultdict(set))

    @property
    def current_leagues(self) -> FrozenSet[int]:
        """The leagues of the newest season the team appears in (D32)."""
        if not self.seasons:
            return frozenset()
        return frozenset(self.seasons[max(self.seasons)])


class _World:
    """What one query tells about the actor's leagues and teams."""

    def __init__(self, everything: bool, league_ids, slug, team_ids):
        self.leagues: Dict[int, _League] = {}
        self.teams: Dict[int, _Team] = {tid: _Team() for tid in team_ids}
        if not (everything or league_ids or slug or team_ids):
            return
        for row in _rows(everything, league_ids, slug, team_ids):
            league_id, league_slug, league_name, team_id, team_name, season = row
            self.leagues[league_id] = _League(league_slug, league_name)
            if team_id is not None:
                self.teams[team_id].name = team_name
                self.teams[team_id].seasons[season].add(league_id)

    def league_by_slug(self, slug: str) -> Optional[int]:
        return next((pk for pk, lg in self.leagues.items() if lg.slug == slug), None)

    def teams_in(self, league_id: Optional[int]) -> List[int]:
        """Granted teams whose current league is ``league_id``; without one, every
        granted team that plays anywhere (a team in no season holds nothing, D32)."""
        return sorted(
            tid
            for tid, team in self.teams.items()
            if (
                team.current_leagues
                if league_id is None
                else league_id in team.current_leagues
            )
        )


def _rows(everything: bool, league_ids, slug, team_ids):
    """The one query: leagues (named or all) UNION the granted teams' SLT rows."""
    named = Q(pk__in=league_ids)
    if slug:
        named |= Q(slug=slug)
    leagues = (
        (League.objects.all() if everything else League.objects.filter(named))
        .annotate(
            team=Value(None, output_field=IntegerField()),
            team_name=Value(None, output_field=CharField()),
            season=Value(None, output_field=CharField()),
        )
        .values_list("pk", "slug", "name", "team", "team_name", "season")
    )
    memberships = SeasonLeagueTeam.teams.through.objects.filter(
        team_id__in=team_ids
    ).values_list(
        "seasonleagueteam__league_id",
        "seasonleagueteam__league__slug",
        "seasonleagueteam__league__name",
        "team_id",
        "team__name",
        "seasonleagueteam__season__slug",
    )
    return list(leagues.union(memberships, all=True))


def _split(held: Iterable[Held]):
    platform = [h for h in held if h.scope == catalogue.PLATFORM]
    league = [h for h in held if h.scope == catalogue.LEAGUE]
    team = [h for h in held if h.scope == catalogue.TEAM]
    return platform, league, team


def _respond(request, payload) -> Response:
    """The payload with an ETag over it; a 304 when the client already has it."""
    body = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    etag = '"%s"' % hashlib.sha256(body.encode()).hexdigest()[:32]
    headers = {
        "ETag": etag,
        "Cache-Control": "private, no-cache",
        "Vary": "Authorization, Cookie",
    }
    if etag in request.headers.get("If-None-Match", ""):
        return Response(status=304, headers=headers)
    return Response(payload, headers=headers)


class _MeView(APIView):
    """Shared setup: every sign-in kind, and anyone may ask about themselves."""

    authentication_classes = (
        TokenAuthentication,
        SessionAuthentication,
        OfficialSessionAuthentication,
    )
    permission_classes = (AllowAny,)


class MyLeaguesView(_MeView):
    @extend_schema(responses=MeLeagueSerializer(many=True))
    def get(self, request):
        actor, _ = bound(request)
        platform, league, team = _split(grants_for(actor))
        system_admin = any(h.preset == "SYSTEM_ADMIN" for h in platform)
        world = _World(
            system_admin,
            {h.league_id for h in league},
            None,
            {h.team_id for h in team},
        )
        roles: Dict[int, Set[str]] = defaultdict(set)
        teams: Dict[int, Set[int]] = defaultdict(set)
        for league_id in world.leagues if system_admin else ():
            roles[league_id].add("SYSTEM_ADMIN")
        for h in league:
            roles[h.league_id].update({h.preset} - {None})
        for h in team:
            for league_id in world.teams[h.team_id].current_leagues:
                roles[league_id].update({h.preset} - {None})
                teams[league_id].add(h.team_id)
        payload = [
            {
                "slug": world.leagues[pk].slug,
                "name": world.leagues[pk].name,
                "roles": sorted(roles[pk]),
                "teams": [
                    {"id": tid, "name": world.teams[tid].name}
                    for tid in sorted(teams[pk])
                ],
            }
            for pk in sorted(
                set(roles) | set(teams), key=lambda pk: world.leagues[pk].name
            )
        ]
        return _respond(request, MeLeagueSerializer(payload, many=True).data)


class MyPermissionsView(_MeView):
    @extend_schema(
        parameters=[
            OpenApiParameter(
                "league",
                str,
                description="League slug; default: the request's active league",
            )
        ],
        responses=MePermissionsSerializer,
    )
    def get(self, request):
        actor, active = bound(request)
        slug = request.query_params.get("league") or None
        platform, league, team = _split(grants_for(actor))
        world = _World(
            False,
            {h.league_id for h in league}
            | ({active} if active and not slug else set()),
            slug,
            {h.team_id for h in team},
        )
        if slug:
            league_id = world.league_by_slug(slug)
            if league_id is None:
                raise NotFound("unknown league")
        else:
            league_id = active if active in world.leagues else None
        actions: Set[str] = set()
        for h in platform:
            actions |= h.actions
        for h in league:
            if league_id is not None and h.league_id == league_id:
                actions |= h.actions
        per_team: Dict[int, Set[str]] = defaultdict(set)
        in_league = set(world.teams_in(league_id))
        for h in team:
            if h.team_id in in_league:
                per_team[h.team_id] |= h.actions
        payload = {
            "league": None if league_id is None else world.leagues[league_id].slug,
            "actions": sorted(actions),
            "teams": [
                {
                    "id": tid,
                    "name": world.teams[tid].name,
                    "actions": sorted(per_team[tid]),
                }
                for tid in sorted(per_team)
            ],
        }
        return _respond(request, MePermissionsSerializer(payload).data)
