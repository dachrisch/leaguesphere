"""``/access/``: the league switcher (R6-2) and role management (R4-1)."""

from django.urls import path

from access.views.roles import LeagueRolesView, PeopleIndexView, TeamRolesView
from access.views.switch import SwitchLeagueView

urlpatterns = [
    path("switch-league/", SwitchLeagueView.as_view(), name="switch-league"),
    path("people/", PeopleIndexView.as_view(), name="access-people"),
    path(
        "people/league/<int:pk>/",
        LeagueRolesView.as_view(),
        name="access-roles-league",
    ),
    path("people/team/<int:pk>/", TeamRolesView.as_view(), name="access-roles-team"),
]
