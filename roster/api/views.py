"""``/api/roster/…`` -- the roster objects over REST.

These endpoints answer the same questions as ``core.roster_port`` (in-process)
and exist for the React app and for anything that speaks HTTP rather than
imports. Both read roster's tables, so verification (through the port) and a
client (through the API) see the same roster.
"""

from datetime import date

from drf_spectacular.utils import extend_schema
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import permissions

from core.authz.drf import CanPermission
from rest_framework.response import Response
from rest_framework.views import APIView

from roster.api.serializers import (
    ActiveBanSerializer,
    GamedayRosterRowSerializer,
    PlayerGamedayLeagueSerializer,
)
from gamedays.models import Gameday
from roster.models import Playerlist
from roster.service.roster_service import RosterService
from roster.service.transfer_ban_service import BanQuery


class RosterGamedayAPIView(APIView):
    """The players available for a team on a gameday."""

    # roster.read; while the area is off, today's `IsAuthenticated` decides.
    permission_classes = [
        CanPermission("roster.read", legacy=permissions.IsAuthenticated)
    ]

    @extend_schema(responses=GamedayRosterRowSerializer(many=True))
    def get(self, request, team_id, gameday_id, **kwargs):
        # An unknown gameday is a 404, never a 500 from the service lookup.
        gameday = get_object_or_404(Gameday, pk=gameday_id)
        rows = RosterService().roster_for_gameday(
            team_id, gameday_id, on_date=gameday.date
        )
        return Response(GamedayRosterRowSerializer(rows, many=True).data)


class PlayerGamedaysAPIView(APIView):
    """Every gameday one roster entry played, grouped by league."""

    permission_classes = [
        CanPermission("roster.read", legacy=permissions.IsAuthenticated)
    ]

    @extend_schema(responses=PlayerGamedayLeagueSerializer(many=True))
    def get(self, request, pk, **kwargs):
        if not Playerlist.objects.filter(pk=pk).exists():
            raise Http404(f"Roster entry {pk} not found")
        player = RosterService().player_gamedays(pk)
        return Response(
            {
                "team_id": player["team_id"],
                "entries": PlayerGamedayLeagueSerializer(
                    player["entries"], many=True
                ).data,
            }
        )


class ActiveBansAPIView(APIView):
    """The players of a team with an active ban on a date (default today)."""

    permission_classes = [
        CanPermission("roster.read", legacy=permissions.IsAuthenticated)
    ]

    @extend_schema(responses=ActiveBanSerializer(many=True))
    def get(self, request, team_id, **kwargs):
        on_date = request.query_params.get("date")
        if on_date:
            try:
                on_date = date.fromisoformat(on_date)
            except ValueError:
                raise Http404(f"Invalid date {on_date!r}, expected YYYY-MM-DD")
        else:
            on_date = timezone.localdate()
        infos = BanQuery.active_ban_infos(team_id, on_date)
        return Response(
            ActiveBanSerializer(
                [info for _, info in sorted(infos.items())], many=True
            ).data
        )
