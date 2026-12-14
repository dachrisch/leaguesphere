"""REST routes for roster (mounted at ``/api/roster/``)."""

from django.urls import path

from roster.api.views import PlayerGamedaysAPIView, RosterGamedayAPIView

urlpatterns = [
    path(
        "team/<int:team_id>/gameday/<int:gameday_id>/",
        RosterGamedayAPIView.as_view(),
        name="roster-api-gameday",
    ),
    path(
        "player/<int:pk>/gamedays/",
        PlayerGamedaysAPIView.as_view(),
        name="roster-api-player-gamedays",
    ),
]
