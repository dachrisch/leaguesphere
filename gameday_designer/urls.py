"""
URL configuration for gameday_designer app.

Exposes REST API for template management.
Note: Frontend app view is in app_urls.py
"""

from django.urls import path, include
from rest_framework.routers import DefaultRouter

from gameday_designer.views import (
    ScheduleTemplateViewSet,
    TeamCreationView,
    TeamBulkCreationView,
    LeagueTeamsView,
    ConfigView,
    SwissSetupView,
    SwissGenerateRoundView,
    SwissStandingsView,
    SwissResetView,
    SwissRoundTimesView,
)

# Create router for ViewSets (for API)
router = DefaultRouter()
# ``/x.json`` would hand every action an unexpected ``format`` argument (500)
router.include_format_suffixes = False
router.register(r"templates", ScheduleTemplateViewSet, basename="template")

app_name = "gameday_designer"

# API URLs (will be mounted at /api/designer/ in main urls.py)
urlpatterns = [
    path("", include(router.urls)),
    path("config/", ConfigView.as_view(), name="config"),
    path("teams/", TeamCreationView.as_view(), name="team-create"),
    path("teams/bulk/", TeamBulkCreationView.as_view(), name="team-bulk-create"),
    path(
        "gamedays/<int:gameday_id>/league-teams/",
        LeagueTeamsView.as_view(),
        name="league-teams",
    ),
    path(
        "gamedays/<int:gameday_id>/swiss/setup/",
        SwissSetupView.as_view(),
        name="swiss-setup",
    ),
    path(
        "gamedays/<int:gameday_id>/swiss/generate-round/",
        SwissGenerateRoundView.as_view(),
        name="swiss-generate-round",
    ),
    path(
        "gamedays/<int:gameday_id>/swiss/standings/",
        SwissStandingsView.as_view(),
        name="swiss-standings",
    ),
    path(
        "gamedays/<int:gameday_id>/swiss/reset/",
        SwissResetView.as_view(),
        name="swiss-reset",
    ),
    path(
        "gamedays/<int:gameday_id>/swiss/round-times/",
        SwissRoundTimesView.as_view(),
        name="swiss-round-times",
    ),
]
