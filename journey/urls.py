from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .api.club_metrics import ClubMetricsView
from .views import JourneyEventViewSet, JourneyViewSet, JourneyDashboardView
from .api.creation_stats import GameCreationStatsViewSet
from .api.officials_selfservice_stats import OfficialsSelfServiceStatsView
from .api.flagfun_registration_stats import FlagFunRegistrationStatsView
from .api.roster_management_stats import RosterManagementStatsView
from .api.club_management_stats import ClubManagementStatsView

router = DefaultRouter()
# ``/x.json`` would hand every action an unexpected ``format`` argument (500)
router.include_format_suffixes = False
router.register(r"events", JourneyEventViewSet, basename="event")
router.register(r"journeys", JourneyViewSet, basename="journey")
router.register(
    r"gameday-creation-stats",
    GameCreationStatsViewSet,
    basename="gameday-creation-stats",
)

urlpatterns = [
    path("", include(router.urls)),
    path(
        "officials-selfservice-stats/",
        OfficialsSelfServiceStatsView.as_view(),
        name="journey-officials-selfservice-stats",
    ),
    path(
        "flagfun-registration-stats/",
        FlagFunRegistrationStatsView.as_view(),
        name="journey-flagfun-registration-stats",
    ),
    path(
        "roster-management-stats/",
        RosterManagementStatsView.as_view(),
        name="journey-roster-management-stats",
    ),
    path(
        "club-management-stats/",
        ClubManagementStatsView.as_view(),
        name="journey-club-management-stats",
    ),
    path(
        "club-metrics/",
        ClubMetricsView.as_view(),
        name="journey-club-metrics",
    ),
    path("dashboard/", JourneyDashboardView.as_view(), name="journey-dashboard"),
]
