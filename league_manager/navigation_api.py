"""The site header's JSON endpoints: omnisearch and the navigation catalogue.

``GET /api/nav/catalogue/`` returns the "Alle Bereiche" sections and the access
links for a header that is not rendered by Django (Scorecard v2).

``GET /api/nav/search/``: permission-filtered omnisearch across the site.

Public read contract: the endpoint answers anonymous GET requests with the
public navigation pages, quick actions, account entries and published
gamedays/teams; session or Knox authentication widens the catalogue to the
caller's permission-filtered menu entries and the gamedays the gameday list
API shows them (including drafts they may see). It never returns player data.
"""

from __future__ import annotations

from typing import Any, Dict, List

from django.db.models import Q
from django.urls import reverse
from django.utils.translation import gettext as _
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from knox.auth import TokenAuthentication
from rest_framework import serializers
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from access.templatetags.access_header import access_header
from gamedays.models import Club, Gameday, Team
from gamedays.permissions import authz_actor
from gamedays.service.club_visibility import public_clubs
from gamedays.service.team_urls import team_dashboard_url
from league_manager.navigation import build_nav_catalogue

THROTTLE_SCOPE = "nav_search"
DEFAULT_LIMIT = 5
MAX_LIMIT = 10
MIN_ENTITY_QUERY_LENGTH = 2

_GROUP_KEYS = ("pages", "actions", "entities", "account")
_ITEM_KINDS = ("page", "action", "club", "team", "gameday", "account")
_ITEM_METHODS = ("get", "post")


class NavSearchItemSerializer(serializers.Serializer):
    id = serializers.CharField()
    kind = serializers.ChoiceField(choices=_ITEM_KINDS)
    label = serializers.CharField()
    sublabel = serializers.CharField(allow_blank=True)
    url = serializers.CharField()
    method = serializers.ChoiceField(choices=_ITEM_METHODS)


class NavSearchGroupSerializer(serializers.Serializer):
    key = serializers.ChoiceField(choices=_GROUP_KEYS)
    label = serializers.CharField()
    items = NavSearchItemSerializer(many=True)


class NavSearchResponseSerializer(serializers.Serializer):
    query = serializers.CharField(allow_blank=True)
    groups = NavSearchGroupSerializer(many=True)
    total = serializers.IntegerField()


class NavCatalogueItemSerializer(serializers.Serializer):
    id = serializers.CharField()
    label = serializers.CharField()
    url = serializers.CharField(allow_blank=True)
    static = serializers.BooleanField()  # opens in a new tab


class NavCatalogueSectionSerializer(serializers.Serializer):
    key = serializers.CharField()
    name = serializers.CharField()
    items = NavCatalogueItemSerializer(many=True)


class NavCatalogueAccessSerializer(serializers.Serializer):
    my_url = serializers.CharField()
    inbox_url = serializers.CharField(allow_null=True)
    open_requests = serializers.IntegerField()


class NavCatalogueNotificationsSerializer(serializers.Serializer):
    unread_count = serializers.IntegerField()
    url = serializers.CharField()


class NavCatalogueResponseSerializer(serializers.Serializer):
    sections = NavCatalogueSectionSerializer(many=True)
    access = NavCatalogueAccessSerializer(allow_null=True)
    notifications = NavCatalogueNotificationsSerializer(allow_null=True)


_QUERY_PARAMETERS = [
    OpenApiParameter(
        name="q",
        type=OpenApiTypes.STR,
        location=OpenApiParameter.QUERY,
        required=False,
        description="Search text, matched as a case-insensitive substring.",
    ),
    OpenApiParameter(
        name="limit",
        type=OpenApiTypes.INT,
        location=OpenApiParameter.QUERY,
        required=False,
        description="Maximum items per group (default 5, capped at 10).",
    ),
]


def _limit_from(request) -> int:
    raw = request.query_params.get("limit")
    try:
        limit = int(raw)
    except (TypeError, ValueError):
        return DEFAULT_LIMIT
    if limit < 1:
        return DEFAULT_LIMIT
    return min(limit, MAX_LIMIT)


def _entry_matches(entry: Dict[str, Any], needle: str) -> bool:
    if not needle:
        return True
    values = [entry.get("label", ""), entry.get("section", "")]
    values.extend(entry.get("keywords") or ())
    return any(needle in str(value).casefold() for value in values)


def _catalogue_item(entry: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "id": entry["id"],
        "kind": entry["kind"],
        "label": entry["label"],
        "sublabel": entry.get("section", ""),
        "url": entry.get("url", ""),
        "method": entry.get("method", "get"),
    }


def _club_items(needle: str, limit: int) -> List[Dict[str, Any]]:
    clubs = (
        public_clubs(
            Club.objects.filter(
                Q(name__icontains=needle)
                | Q(display_name__icontains=needle)
                | Q(slug__icontains=needle)
            )
        )
        .only("id", "name", "slug")
        .order_by("name")[:limit]
    )
    return [
        {
            "id": f"club-{club.pk}",
            "kind": "club",
            "label": club.name,
            "sublabel": _("league_manager.nav.search.club"),
            "url": reverse("club-detail", kwargs={"slug": club.slug}),
            "method": "get",
        }
        for club in clubs
    ]


def _team_items(needle: str, limit: int) -> List[Dict[str, Any]]:
    teams = (
        Team.objects.filter(
            Q(name__icontains=needle) | Q(description__icontains=needle)
        )
        .select_related("club")
        .only("id", "name", "description", "club_id", "is_sg", "club__slug")
        .order_by("description")[:limit]
    )
    return [
        {
            "id": f"team-{team.pk}",
            "kind": "team",
            "label": team.description,
            "sublabel": _("league_manager.nav.search.team"),
            "url": team_dashboard_url(team),
            "method": "get",
        }
        for team in teams
    ]


def _gameday_items(request, needle: str, limit: int) -> List[Dict[str, Any]]:
    gamedays = (
        Gameday.objects.visible_to(authz_actor(request))
        .filter(Q(name__icontains=needle) | Q(date__icontains=needle))
        .select_related("league")
        .only(
            "id",
            "name",
            "date",
            "status",
            "author_id",
            "league_id",
            "league__name",
        )
        .order_by("-date", "name")[:limit]
    )
    return [
        {
            "id": f"gameday-{gameday.pk}",
            "kind": "gameday",
            "label": gameday.name,
            "sublabel": f"{gameday.date:%d.%m.%Y} · {gameday.league.name}",
            "url": reverse("league-gameday-detail", kwargs={"pk": gameday.pk}),
            "method": "get",
        }
        for gameday in gamedays
    ]


def _groups(request, query: str, limit: int) -> List[Dict[str, Any]]:
    catalogue = build_nav_catalogue(request)
    needle = query.casefold()
    pages = []
    actions = []
    accounts = []
    for entry in catalogue.entries:
        kind = entry.get("kind")
        if kind == "page":
            if query and _entry_matches(entry, needle):
                pages.append(_catalogue_item(entry))
        elif kind == "action":
            if _entry_matches(entry, needle):
                actions.append(_catalogue_item(entry))
        elif kind == "account":
            if _entry_matches(entry, needle):
                accounts.append(_catalogue_item(entry))

    entities: List[Dict[str, Any]] = []
    if len(query) >= MIN_ENTITY_QUERY_LENGTH:
        entities = (
            _club_items(query, limit)
            + _team_items(query, limit)
            + _gameday_items(request, query, limit)
        )
    return [
        {
            "key": "pages",
            "label": _("league_manager.nav.search.pages"),
            "items": pages[:limit],
        },
        {
            "key": "actions",
            "label": _("league_manager.nav.search.actions"),
            "items": actions[:limit],
        },
        {
            "key": "entities",
            "label": _("league_manager.nav.search.entities"),
            "items": entities,
        },
        {
            "key": "account",
            "label": _("league_manager.nav.account_section"),
            "items": accounts[:limit],
        },
    ]


class NavSearchView(APIView):
    """Omnisearch across navigation pages, actions, teams and gamedays.

    Public read contract: GET only; a guest receives only public navigation
    entries and published gamedays/teams/clubs, while session or Knox
    authentication yields the caller's permission-filtered entries and drafts.
    """

    public_read = True
    authentication_classes = [TokenAuthentication, SessionAuthentication]
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = THROTTLE_SCOPE
    http_method_names = ["get", "head", "options"]

    @extend_schema(
        parameters=_QUERY_PARAMETERS,
        responses={200: NavSearchResponseSerializer},
    )
    def get(self, request):
        query = (request.query_params.get("q") or "").strip()
        limit = _limit_from(request)
        groups = _groups(request, query, limit)
        total = sum(len(group["items"]) for group in groups)
        serializer = NavSearchResponseSerializer(
            {"query": query, "groups": groups, "total": total}
        )
        return Response(serializer.data)


class NavCatalogueView(APIView):
    """The "Alle Bereiche" sections and the access links of the site header.

    Public read contract: GET only; a guest receives the public sections and no
    access links, a session or Knox user what their own header shows.
    """

    public_read = True
    authentication_classes = [TokenAuthentication, SessionAuthentication]
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = THROTTLE_SCOPE
    http_method_names = ["get", "head", "options"]

    @extend_schema(responses={200: NavCatalogueResponseSerializer})
    def get(self, request):
        from notifications.service import unread_count

        access = access_header({"request": request})
        user = getattr(request, "user", None)
        notifications = None
        if user is not None and getattr(user, "is_authenticated", False):
            notifications = {
                "unread_count": unread_count(user),
                "url": reverse("notifications-list"),
            }
        serializer = NavCatalogueResponseSerializer(
            {
                "sections": build_nav_catalogue(request).sections,
                "access": access
                and {
                    "my_url": access["my_url"],
                    "inbox_url": access["inbox_url"],
                    "open_requests": access["count"],
                },
                "notifications": notifications,
            }
        )
        return Response(serializer.data)
