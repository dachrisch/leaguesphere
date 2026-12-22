from datetime import timedelta
from django.db.models import (
    Prefetch,
    F,
    ExpressionWrapper,
    DurationField,
    Max,
    Q,
    Count,
)
from django.db.models.functions import Abs
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.http import condition
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import viewsets, filters
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import IsAuthenticated
from core.authz.drf import CanPermission
from core.etag import build_etag
from gamedays.models import (
    Club,
    Gameday,
    Gameinfo,
    Gameresult,
    League,
    Season,
    Team,
)
from gamedays.service.club_metrics import (
    club_team_queryset,
    resolve_club,
    venue_gameday_q,
)
from gamedays.service.draft_visibility import hide_drafts
from .progress_serializers import GamedayProgressSerializer


class GameProgressPagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 100


def _name_state(model):
    rows = model.objects.order_by("pk").values_list("pk", "name", "slug")
    return "|".join(f"{pk}:{name}:{slug}" for pk, name, slug in rows)


def generate_game_progress_etag(request):
    """ETag over the query, the moving window and the feed's state.

    League/Season have no updated_at, so their names are hashed; the window
    bounds move with today; club/team edits change the club filter; gameday,
    game and result edits change the serialized body (status, scores).
    """
    today = timezone.now().date()
    start_date = today - timedelta(days=7)
    end_date = today + timedelta(days=14)
    parts = [
        request.GET.urlencode() or "all",
        f"window:{start_date.isoformat()}:{end_date.isoformat()}",
    ]
    for model in (Club, Team, Gameday, Gameinfo, Gameresult):
        aggregate = model.objects.aggregate(count=Count("pk"), latest=Max("updated_at"))
        parts.append(f"{aggregate['count']}:{aggregate['latest']}")
    sg_memberships = Team.sg_clubs.through.objects.aggregate(
        count=Count("pk"), latest=Max("id")
    )
    parts.append(f"sg:{sg_memberships['count']}:{sg_memberships['latest']}")
    parts.append(_name_state(League))
    parts.append(_name_state(Season))
    return build_etag("game-progress", *parts)


class GameProgressViewSet(viewsets.ReadOnlyModelViewSet):
    """
    Read-only viewset for game progress dashboard.
    Returns gamedays within a configurable time window (-7 to +14 days from today)
    with all associated games and scores denormalized in the response.
    """

    serializer_class = GamedayProgressSerializer
    permission_classes = [CanPermission("analytics.read", legacy=IsAuthenticated)]
    pagination_class = GameProgressPagination
    filter_backends = [filters.OrderingFilter]
    # Default ordering surfaces the gamedays closest to "today" first (see
    # `distance_from_today` annotation) so today's games land on the first page
    # and aren't pushed off the end by the lookback window.
    ordering = ["distance_from_today", "date"]
    ordering_fields = ["date", "name"]

    @extend_schema(
        parameters=[
            OpenApiParameter(
                "league",
                OpenApiTypes.STR,
                OpenApiParameter.QUERY,
                description="Filter gamedays by league name (contains).",
            ),
            OpenApiParameter(
                "season",
                OpenApiTypes.STR,
                OpenApiParameter.QUERY,
                description="Filter gamedays by season name (contains).",
            ),
            OpenApiParameter(
                "club",
                OpenApiTypes.STR,
                OpenApiParameter.QUERY,
                description="Filter gamedays involving a club's teams or hosted at its venue (id or slug).",
            ),
        ]
    )
    @method_decorator(condition(etag_func=generate_game_progress_etag))
    def list(self, request, *args, **kwargs):
        return super().list(request, *args, **kwargs)

    def get_queryset(self):
        """
        Return gamedays within the progress dashboard window:
        - Past: 7 days ago
        - Future: 14 days from today

        Ordered by absolute distance from today (closest first) so the most
        relevant gamedays appear on page 1; ties break by date ascending.
        """
        today = timezone.now().date()
        start_date = today - timedelta(days=7)
        end_date = today + timedelta(days=14)

        queryset = hide_drafts(
            Gameday.objects.filter(
                date__gte=start_date,
                date__lte=end_date,
            ),
            None,
            legacy_public=True,
        ).annotate(
            distance_from_today=Abs(
                ExpressionWrapper(F("date") - today, output_field=DurationField())
            )
        )

        league = self.request.query_params.get("league")
        if league:
            queryset = queryset.filter(league__name__icontains=league)

        season = self.request.query_params.get("season")
        if season:
            queryset = queryset.filter(season__name__icontains=season)

        club_raw = self.request.query_params.get("club")
        if club_raw not in (None, ""):
            club = resolve_club(club_raw)
            if club is None:
                queryset = queryset.none()
            else:
                team_pks = club_team_queryset(club).order_by().values("pk")
                club_query = Q(gameinfo__gameresult__team_id__in=team_pks)
                venue_query = venue_gameday_q(club)
                if venue_query is not None:
                    club_query |= venue_query
                queryset = queryset.filter(club_query).distinct()

        results_prefetch = Prefetch(
            "gameinfo_set__gameresult_set",
            queryset=Gameresult.objects.select_related("team", "team__club"),
        )

        queryset = queryset.select_related(
            "league",
            "season",
        ).prefetch_related(
            "gameinfo_set",
            results_prefetch,
        )

        return queryset
