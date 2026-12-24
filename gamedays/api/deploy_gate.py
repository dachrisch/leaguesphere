"""Public read-only deploy gate endpoint (``GET /api/deploy-gate/``).

Serves the counts of :func:`gamedays.service.deploy_gate.deploy_gate_counts`
to CircleCI's ``auto_approve_hold_production`` job. Counts only: no gameday,
team, club or player names leave this endpoint.
"""

from django.utils.cache import add_never_cache_headers
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from gamedays.service.deploy_gate import deploy_gate_counts


class DeployGateResponseSerializer(serializers.Serializer):
    active_games = serializers.IntegerField()
    upcoming_games = serializers.IntegerField()
    window_hours = serializers.IntegerField()
    checked_at = serializers.DateTimeField()


class DeployGateAPIView(APIView):
    """Public deploy gate: active and upcoming game counts (no names).

    Anonymous GET only. ``active_games`` counts games on today's
    (Europe/Berlin) gamedays that are neither finished nor planned;
    ``upcoming_games`` counts games starting within the next ``window_hours``.
    Draft gamedays are included. Never cached.
    """

    public_read = True
    permission_classes = [AllowAny]

    @extend_schema(responses=DeployGateResponseSerializer)
    def get(self, request):
        response = Response(deploy_gate_counts())
        add_never_cache_headers(response)
        return response
