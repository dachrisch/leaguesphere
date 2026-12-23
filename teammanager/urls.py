from django.urls import path
from teammanager.team_create import TeamCreateView
from teammanager.team_leave_rename import (
    TeamLeaveRenameCreateView,
    TeamLeaveRenameDetailView,
    TeamLeaveRenameListView,
    can_request_team_leave_rename,
)
from teammanager.views import (
    createteam,
    showteams,
    teamdetail,
    deleteteam,
    editteam,
    createuser,
    edituser,
    deleteuser,
    playerdetail,
    showachievements,
    uploadplayerscsv,
)

urlpatterns = [
    path("addteam/", createteam, name="addteam"),
    path("", showteams, name="teammanager"),
    path("team/new/", TeamCreateView.as_view(), name="team-create"),
    path("team/<int:team_id>", teamdetail, name="teamdetail"),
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
    path("deleteteam/<int:team_id>", deleteteam, name="deleteteam"),
    path("editteam/<int:team_id>", editteam, name="editteam"),
    path("createuser/<int:team_id>", createuser, name="createuser"),
    path("edituser/<int:user_id>", edituser, name="edituser"),
    path("deleteuser/<int:user_id>", deleteuser, name="deleteuser"),
    path("playerdetail/<int:player_id>", playerdetail, name="playerdetail"),
    path("achievements/", showachievements, name="showachievements"),
    path("uploadplayers/<int:team_id>", uploadplayerscsv, name="uploadplayerscsv"),
]
