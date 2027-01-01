"""``/access/``: the league switcher (R6-2), role management (R4-1),
invitations (R4-2), access requests (R4-7), team join links (R4-8) and the
audit view (R4-5). The requests hub lives at ``/requests/``; the old
``/access/inbox/`` URL redirects there.
"""

from django.urls import path
from django.views.generic import RedirectView

from access.views.audit import LeagueAuditView
from access.views.impersonation import (
    ImpersonationPickerView,
    ImpersonationStartView,
    ImpersonationStopView,
)
from access.views.invite import AcceptInvitationView
from access.views.join import JoinTeamView
from access.views.requests import AccessIndexView, MyAccessView
from access.views.roles import (
    AssociationRolesView,
    ClubRolesView,
    LeagueRolesView,
    PeopleIndexView,
    PlatformRolesView,
    TeamRolesView,
    UserRolesView,
)
from access.views.switch import SwitchLeagueView

urlpatterns = [
    path("", AccessIndexView.as_view(), name="access-index"),
    path("my/", MyAccessView.as_view(), name="access-my"),
    path(
        "inbox/",
        RedirectView.as_view(
            pattern_name="requests-inbox", permanent=True, query_string=True
        ),
        name="access-inbox-legacy",
    ),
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
    path(
        "people/association/<int:pk>/",
        AssociationRolesView.as_view(),
        name="access-roles-association",
    ),
    path(
        "people/platform/",
        PlatformRolesView.as_view(),
        name="access-roles-platform",
    ),
    path("people/user/<int:pk>/", UserRolesView.as_view(), name="access-roles-user"),
    path(
        "impersonate/",
        ImpersonationPickerView.as_view(),
        name="access-impersonate",
    ),
    path(
        "impersonate/start/",
        ImpersonationStartView.as_view(),
        name="access-impersonate-start",
    ),
    path(
        "impersonate/stop/",
        ImpersonationStopView.as_view(),
        name="access-impersonate-stop",
    ),
    path("invite/", AcceptInvitationView.as_view(), name="access-invite"),
    path("join/", JoinTeamView.as_view(), name="access-join"),
]
