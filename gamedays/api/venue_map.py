"""Public read-only venue map JSON endpoint (#3245).

Anonymous, query-flat and ETag'd. The ETag hashes the canonical query and the
whole payload, so any change to clubs, venue coordinates, teams, SG or
SeasonLeagueTeam memberships, names or upcoming gamedays changes the body and
therefore invalidates stale 304 caches.
"""

import json

from django.utils.decorators import method_decorator
from django.utils.translation import gettext as _
from django.views.decorators.http import condition
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from core.etag import build_etag
from gamedays.api.venue_map_serializers import VenueMapResponseSerializer
from gamedays.service.venue_map import (
    InvalidVenueMapFilter,
    build_venue_map_payload,
    load_venue_map_state,
    parse_venue_map_query,
)


def _django_request(request):
    return getattr(request, "_request", request)


def _canonical_query(raw_params) -> str:
    items = []
    for key in sorted(raw_params.keys()):
        values = (
            raw_params.getlist(key)
            if hasattr(raw_params, "getlist")
            else [raw_params.get(key)]
        )
        for value in values:
            items.append((key, value))
    return json.dumps(items, ensure_ascii=False, separators=(",", ":"))


def venue_map_payload(request, *, today=None) -> dict:
    """Build the payload once per request (shared by ETag and view)."""
    django_request = _django_request(request)
    cached = getattr(django_request, "_venue_map_payload", None)
    if cached is not None:
        return cached
    filters = parse_venue_map_query(django_request.GET)
    state = load_venue_map_state(today=today)
    payload = build_venue_map_payload(state, filters)
    django_request._venue_map_payload = payload
    return payload


def generate_venue_map_etag(request) -> str:
    """ETag over the canonical query and the payload that would be served."""
    django_request = _django_request(request)
    query = _canonical_query(django_request.GET)
    try:
        payload = venue_map_payload(request)
    except InvalidVenueMapFilter:
        return build_etag("venue-map", "invalid", query)
    return build_etag(
        "venue-map",
        query,
        json.dumps(payload, sort_keys=True, separators=(",", ":")),
    )


class VenueMapAPIView(APIView):
    """Public read-only venue map markers and coverage list.

    Anonymous GET only; query parameters ``league`` (id or slug), ``season``
    (id or slug), ``association`` (id or abbr) and ``category`` (adults,
    women, youth). Returns markers with club/venue/team/next-gameday data and
    the coverage list of clubs missing a venue or coordinates. Drafts are
    hidden and no player data is exposed.
    """

    public_read = True
    permission_classes = [AllowAny]

    @extend_schema(
        parameters=[
            OpenApiParameter(
                "league",
                OpenApiTypes.STR,
                OpenApiParameter.QUERY,
                description="Filter clubs by league id or slug (via SeasonLeagueTeam).",
            ),
            OpenApiParameter(
                "season",
                OpenApiTypes.STR,
                OpenApiParameter.QUERY,
                description="Filter clubs by season id or slug (via SeasonLeagueTeam).",
            ),
            OpenApiParameter(
                "association",
                OpenApiTypes.STR,
                OpenApiParameter.QUERY,
                description="Filter clubs by association id or abbr.",
            ),
            OpenApiParameter(
                "category",
                OpenApiTypes.STR,
                OpenApiParameter.QUERY,
                description="Filter clubs by team category bucket: adults, women or youth.",
            ),
        ],
        responses=VenueMapResponseSerializer,
    )
    @method_decorator(condition(etag_func=generate_venue_map_etag))
    def get(self, request):
        try:
            payload = venue_map_payload(request)
        except InvalidVenueMapFilter:
            return Response(
                {"detail": _("gamedays.venue_map.invalid_category")},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(payload)
