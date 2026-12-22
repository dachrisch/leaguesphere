"""``/access/``: the league switcher (R6-2), role management (R4-1),
invitations (R4-2), access requests (R4-7) and team join links (R4-8) and the audit view (R4-5).
"""

from django.urls import path

from access.views.audit import LeagueAuditView
from access.views.invite import AcceptInvitationView
from access.views.join import JoinTeamView
from access.views.requests import InboxView, MyAccessView
from access.views.roles import (
    ClubRolesView,
    LeagueRolesView,
    PeopleIndexView,
    TeamRolesView,
)
from access.views.switch import SwitchLeagueView

urlpatterns = [
    path("my/", MyAccessView.as_view(), name="access-my"),
    path("inbox/", InboxView.as_view(), name="access-inbox"),
    path("switch-league/", SwitchLeagueView.as_view(), name="switch-league"),
    path("people/", PeopleIndexView.as_view(), name="access-people"),
    path(
        "people/league/<int:pk>/",
        LeagueRolesView.as_view(),
        name="access-roles-league",
    ),
    path(
        "people/league/<int:pk>/audit/",
        LeagueAuditView.as_view(),
        name="access-audit-league",
    ),
    path("people/team/<int:pk>/", TeamRolesView.as_view(), name="access-roles-team"),
    path("people/club/<int:pk>/", ClubRolesView.as_view(), name="access-roles-club"),
    path("invite/", AcceptInvitationView.as_view(), name="access-invite"),
    path("join/", JoinTeamView.as_view(), name="access-join"),
]
