from django.urls import path

from teammanager.overview import TeamOverviewView
from teammanager.team_create import TeamCreateView
from teammanager.team_leave_rename import (
    TeamLeaveRenameCreateView,
    TeamLeaveRenameDetailView,
    TeamLeaveRenameListView,
)
from teammanager.views import showachievements

urlpatterns = [
    path("", TeamOverviewView.as_view(), name="teammanager"),
    path("team/new/", TeamCreateView.as_view(), name="team-create"),
    path(
        "team/<int:team_id>/leave-rename/",
        TeamLeaveRenameCreateView.as_view(),
        name="team-leave-rename-create",
    ),
    path(
        "team-leave/",
        TeamLeaveRenameListView.as_view(),
        name="team-leave-rename-list",
    ),
    path(
        "team-leave/status/<str:status>/",
        TeamLeaveRenameListView.as_view(),
        name="team-leave-rename-status",
    ),
    path(
        "team-leave/<int:pk>/",
        TeamLeaveRenameDetailView.as_view(),
        name="team-leave-rename-detail",
    ),
    path("achievements/", showachievements, name="showachievements"),
]
