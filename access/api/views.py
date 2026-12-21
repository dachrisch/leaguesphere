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

``/me/leagues`` lists membership from league and team grants and from
``SYSTEM_ADMIN``. Other platform presets (``OFFICIALS_COORDINATOR``) hold their
actions in every league but make no one a member of one; ``/me/permissions``
shows their actions.
"""

import hashlib
import json
from collections import defaultdict
from typing import Dict, Set

from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from knox.auth import TokenAuthentication
from rest_framework.authentication import SessionAuthentication
from rest_framework.exceptions import NotFound
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from access.api.serializers import MeLeagueSerializer, MePermissionsSerializer
from access.authentication import OfficialSessionAuthentication
from access.policy import TEAM_OBJECT_ACTIONS
from access.service.membership import membership
from core.authz.drf import bound


def _matches(if_none_match: str, etag: str) -> bool:
    """RFC 9110: ``*`` or any listed tag, weak or strong, matches."""
    tags = {tag.strip().removeprefix("W/") for tag in if_none_match.split(",")}
    return "*" in tags or etag in tags


def _respond(request, payload) -> Response:
    """The payload with an ETag over it; a 304 when the client already has it."""
    body = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    etag = '"%s"' % hashlib.sha256(body.encode()).hexdigest()[:32]
    headers = {
        "ETag": etag,
        "Cache-Control": "private, no-cache",
        "Vary": "Authorization, Cookie",
    }
    if _matches(request.headers.get("If-None-Match", ""), etag):
        return Response(status=304, headers=headers)
    return Response(payload, headers=headers)


class _MeView(APIView):
    """Shared setup: every sign-in kind, and anyone may ask about themselves.

    An anonymous caller gets 200 with empty data, not 401: neither R27 nor the
    plan row asks for a refusal, and a guard reads "no leagues, no actions" as
    "show nothing", which is all it may do for a visitor (R60).
    """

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
        member = membership(actor)
        league, team, world = member.league, member.team, member.world
        system_admin = member.system_admin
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
        for h in member.club:
            for league_id in world.clubs[h.club_id].current_leagues:
                roles[league_id].update({h.preset} - {None})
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
        responses={
            200: MePermissionsSerializer,
            404: OpenApiResponse(description="The league in ``league`` does not exist"),
        },
    )
    def get(self, request):
        actor, active = bound(request)
        slug = request.query_params.get("league") or None
        member = membership(
            actor,
            slug=slug,
            extra_league_ids={active} if active and not slug else (),
            all_leagues=False,
        )
        platform, league, team, world = (
            member.platform,
            member.league,
            member.team,
            member.world,
        )
        club = member.club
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
        for h in club:
            if league_id is None or league_id in world.clubs[h.club_id].current_leagues:
                actions |= h.actions
        # Like the kernel: rights over the team itself count only in its current
        # league once a league is named (D32); game actions follow the game, in
        # any league (D27, D46), so they are listed whatever the league. For
        # game actions this is an upper bound: the kernel still checks each
        # game (the team must play or officiate it, and a completed game takes
        # no score). Guards are cosmetic (R60); the server decides.
        per_team: Dict[int, Set[str]] = defaultdict(set)
        for h in team:
            held = h.actions
            if league_id is not None and (
                league_id not in world.teams[h.team_id].current_leagues
            ):
                held = held - TEAM_OBJECT_ACTIONS
            if held:
                per_team[h.team_id] |= held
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
