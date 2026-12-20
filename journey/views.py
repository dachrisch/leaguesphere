from rest_framework import viewsets, permissions, status
from rest_framework.decorators import action
from rest_framework.response import Response
from django.utils import timezone
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy
from datetime import timedelta
from django.db.models import Count
from django.core.exceptions import PermissionDenied
from django.http import HttpResponseForbidden
from django.views.generic import TemplateView
from django.contrib.auth.mixins import LoginRequiredMixin

from core.authz import REFUSED_DETAIL, decide
from core.authz.views import CanRequiredMixin
from gamedays.permissions import authz_actor

from .models import Journey, JourneyEvent
from .serializers import JourneySerializer, JourneyEventSerializer

DASHBOARD_REFUSAL = gettext_lazy("journey.dashboard.access_denied")
PERMISSION_DENIED_DETAIL = gettext_lazy("journey.api.permission_denied")


def reaches_all_journeys(request) -> bool:
    """May this request reach everyone's rows? Reading them is
    ``analytics.read``; changing or deleting another user's row is a platform
    write, ``platform.configure`` (a system admin's, R3-9 review). While the
    switches are off, staff do both, as before."""
    if request.method in permissions.SAFE_METHODS:
        return reads_all_journeys(request)
    return decide(
        authz_actor(request),
        "platform.configure",
        legacy=lambda: bool(request.user.is_staff),
    )


def reads_all_journeys(request) -> bool:
    """Everyone's journeys and the usage analytics are ``analytics.read``, a
    system admin's (R3-9), decided through the platform ``misc`` switch; while
    it is off, staff, as before."""
    return decide(
        authz_actor(request),
        "analytics.read",
        legacy=lambda: bool(request.user.is_staff),
    )


def reads_aggregate_stats(request) -> bool:
    """The aggregate event counts (``events/stats/``): ``analytics.read`` too,
    legacy "any signed-in user" - that is what the counts answered before
    R5-3, and *off* must keep it (the view is ``IsAuthenticated``)."""
    return decide(
        authz_actor(request),
        "analytics.read",
        legacy=lambda: bool(request.user and request.user.is_authenticated),
    )


class JourneyEventViewSet(viewsets.ModelViewSet):
    """The signed-in user's own journey events.

    Self-service: a write records the caller's own journey (``create`` picks
    the caller's journey, ``get_queryset`` limits every other row to the
    caller's own). Holders of ``analytics.read`` read everyone's; changing or
    deleting another user's needs ``platform.configure``.
    """

    self_service = True
    serializer_class = JourneyEventSerializer
    permission_classes = [permissions.IsAuthenticated]
    queryset = JourneyEvent.objects.all()

    def create(self, request, *args, **kwargs):
        """Create event and handle journey boundaries (login/inactivity)."""
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        # Get or create active journey
        journey = self._get_or_create_journey(request.user)

        # Create event
        serializer.save(journey=journey)
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    def _get_or_create_journey(self, user):
        """Get active journey or create new one if inactive."""
        from django.conf import settings

        inactivity_minutes = getattr(settings, "JOURNEY_INACTIVITY_MINUTES", 30)
        inactivity_threshold = timezone.now() - timedelta(minutes=inactivity_minutes)

        # Get the most recent journey
        active_journey = Journey.objects.filter(
            user=user, ended_at__isnull=True
        ).first()

        if active_journey:
            # Check if the last event was recent
            last_event = active_journey.events.order_by("-created_at").first()
            if last_event and last_event.created_at < inactivity_threshold:
                # Journey is inactive, close it and create new one
                active_journey.ended_at = timezone.now()
                active_journey.save()
                return Journey.objects.create(user=user)
            return active_journey
        else:
            # No active journey, create one
            return Journey.objects.create(user=user)

    def get_queryset(self):
        """Filter events by authenticated user and optionally by journey/event_name."""
        if reaches_all_journeys(self.request):
            qs = JourneyEvent.objects.all()
        else:
            qs = JourneyEvent.objects.filter(journey__user=self.request.user)

        journey_id = self.request.query_params.get("journey")
        if journey_id:
            qs = qs.filter(journey_id=journey_id)

        event_name = self.request.query_params.get("event_name")
        if event_name:
            qs = qs.filter(event_name=event_name)

        event_name_in = self.request.query_params.get("event_name__in")
        if event_name_in:
            qs = qs.filter(event_name__in=event_name_in.split(","))

        return qs.order_by("created_at")

    @action(detail=False, methods=["get"])
    def stats(self, request):
        """Return aggregate event counts for the last 7 days.

        The counts cover everybody's events, so reading them is
        ``analytics.read`` (R5-3, R3-9); while the platform ``misc`` area is
        *off* any signed-in user reads them, as before.
        """
        if not reads_aggregate_stats(request):
            return Response({"detail": _("journey.api.permission_denied")}, status=403)

        seven_days_ago = timezone.now() - timedelta(days=7)
        filters = {"created_at__gte": seven_days_ago}

        events = JourneyEvent.objects.filter(**filters)
        stats = (
            events.values("event_name").annotate(count=Count("id")).order_by("-count")
        )
        return Response(
            {
                "stats": list(stats),
                "total_events": events.count(),
                "unique_event_types": len(list(stats)),
            }
        )

    @action(detail=False, methods=["get"])
    def adoption(self, request):
        """Return adoption metrics for staff users (``analytics.read``)."""
        if not reads_all_journeys(request):
            return Response({"detail": _("journey.api.permission_denied")}, status=403)

        thirty_days_ago = timezone.now() - timedelta(days=30)
        events = JourneyEvent.objects.filter(created_at__gte=thirty_days_ago)

        # Optimization: Single query to get all counts
        counts = events.values("event_name").annotate(count=Count("id"))
        count_map = {item["event_name"]: item["count"] for item in counts}

        def get_count(name):
            return count_map.get(name, 0)

        from .api.roster_management_stats import build_roster_management_stats

        roster = build_roster_management_stats([30])["windows"]["30"]["adoption"]

        return Response(
            {
                "gameday": {
                    "opens": get_count("gameday_designer_opened"),
                    "published": get_count("gameday_published"),
                    "templates": get_count("template_used"),
                    "migrations": get_count("gameday_migrated"),
                },
                "passcheck": {
                    "opens": get_count("passcheck_started"),
                    "completed": get_count("roster_submitted"),
                },
                "scorecard": {
                    "opens": get_count("game_started"),
                    "matches": get_count("game_completed"),
                },
                "roster": roster,
            }
        )


class JourneyViewSet(viewsets.ModelViewSet):
    """The signed-in user's own journeys.

    Self-service: ``get_queryset`` limits every row to the caller's own;
    holders of ``analytics.read`` (staff while the switch is off) reach
    everyone's; changing or deleting another user's needs ``platform.configure``.
    """

    self_service = True
    serializer_class = JourneySerializer
    permission_classes = [permissions.IsAuthenticated]
    queryset = Journey.objects.all()

    def get_queryset(self):
        """Filter journeys by authenticated user or reach all (see
        ``reaches_all_journeys``)."""
        if reaches_all_journeys(self.request):
            return Journey.objects.all().order_by("-started_at")
        return Journey.objects.filter(user=self.request.user).order_by("-started_at")

    @action(detail=False, methods=["get"])
    def sessions(self, request):
        """Return per-session user journeys (``analytics.read``) for the last N days."""
        if not reads_all_journeys(request):
            return Response({"detail": _("journey.api.permission_denied")}, status=403)

        try:
            days = int(request.query_params.get("days", 7))
            days = min(max(days, 1), 365)
        except (TypeError, ValueError):
            days = 7

        from .api.session_report import build_session_report

        return Response(build_session_report(days=days))


class JourneyDashboardView(LoginRequiredMixin, CanRequiredMixin, TemplateView):
    """The usage dashboard: ``analytics.read`` (R3-9); staff while the
    platform ``misc`` switch is off. A refusal keeps today's plain 403."""

    template_name = "journey_dashboard/index.html"
    login_url = "login"
    can_action = "analytics.read"

    def legacy_check(self):
        return bool(self.request.user.is_staff)

    def dispatch(self, request, *args, **kwargs):
        # LoginRequiredMixin redirects the anonymous to the login first
        try:
            return super().dispatch(request, *args, **kwargs)
        except PermissionDenied as refused:
            if refused.args != (REFUSED_DETAIL,):
                raise  # not the gate's refusal: answered as any other
            return HttpResponseForbidden(DASHBOARD_REFUSAL)
