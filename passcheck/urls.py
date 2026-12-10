"""Passcheck's own routes.

Phase R2 moved roster management to ``/roster/…``. What stays is the
verification surface: the React app's home page, the team picker and the
"no team for this account" page -- plus redirects for every old management path
so bookmarks and search results keep working.

The redirects are deliberately **not** permanent (302): the alpha phase has to
be able to flip reads back to passcheck's frozen tables, and a 301 would be
cached in browsers for the rest of the rollback.
"""

from django.urls import path
from django.views.generic import RedirectView, TemplateView

from passcheck.views import AllTeamListView, PasscheckView

PASSCHECK_APP = "passcheck-app-view"
PASSCHECK_TEAM_NOT_EXISTENT = "passcheck-team-not-existent"
PASSCHECK_LIST_FOR_ALL_TEAMS = "passcheck-list-for-all-teams"

urlpatterns = [
    path("", PasscheckView.as_view(), name=PASSCHECK_APP),
    path(
        "team/all/list/",
        AllTeamListView.as_view(),
        name=PASSCHECK_LIST_FOR_ALL_TEAMS,
        kwargs={"app": "passcheck"},
    ),
    path(
        "team/not-existent/",
        TemplateView.as_view(template_name="passcheck/team-not-existent.html"),
        name=PASSCHECK_TEAM_NOT_EXISTENT,
    ),
    # -- moved to roster (Phase R2): old management paths redirect -------------
    path(
        "team/<int:pk>/list/",
        RedirectView.as_view(
            pattern_name="roster-list", query_string=True, permanent=False
        ),
        name="passcheck-roster-list-redirect",
    ),
    path(
        "team/<int:pk>/list/<int:season>/",
        RedirectView.as_view(
            pattern_name="roster-list-for-year", query_string=True, permanent=False
        ),
        name="passcheck-roster-list-for-year-redirect",
    ),
    path(
        "team/<int:pk>/list/season/<int:season_id>/",
        RedirectView.as_view(
            pattern_name="roster-list-for-season", query_string=True, permanent=False
        ),
        name="passcheck-roster-list-for-season-redirect",
    ),
    path(
        "team/<int:pk>/season/<int:season_id>/carryover/",
        RedirectView.as_view(
            pattern_name="roster-carryover", query_string=True, permanent=False
        ),
        name="passcheck-roster-carryover-redirect",
    ),
    path(
        "player/create/",
        RedirectView.as_view(
            pattern_name="roster-player-create", query_string=True, permanent=False
        ),
        name="passcheck-player-create-redirect",
    ),
    path(
        "player/<int:pk>/update/",
        RedirectView.as_view(
            pattern_name="roster-player-update", query_string=True, permanent=False
        ),
        name="passcheck-player-update-redirect",
    ),
    path(
        "player/<int:pk>/delete/",
        RedirectView.as_view(
            pattern_name="roster-player-delete", query_string=True, permanent=False
        ),
        name="passcheck-player-delete-redirect",
    ),
    path(
        "player/<int:pk>/leave/",
        RedirectView.as_view(
            pattern_name="roster-player-leave", query_string=True, permanent=False
        ),
        name="passcheck-player-leave-redirect",
    ),
    path(
        "player/<int:pk>/reactivate/",
        RedirectView.as_view(
            pattern_name="roster-player-reactivate", query_string=True, permanent=False
        ),
        name="passcheck-player-reactivate-redirect",
    ),
    path(
        "player/<int:pk>/history/",
        RedirectView.as_view(
            pattern_name="roster-player-history", query_string=True, permanent=False
        ),
        name="passcheck-player-history-redirect",
    ),
    path(
        "player/<int:pk>/transfer/",
        RedirectView.as_view(
            pattern_name="roster-player-transfer", query_string=True, permanent=False
        ),
        name="passcheck-player-transfer-redirect",
    ),
    path(
        "player/<int:pk>/games/list/<int:year>/",
        RedirectView.as_view(
            pattern_name="roster-player-games-list", query_string=True, permanent=False
        ),
        name="passcheck-player-games-list-for-year-redirect",
    ),
    path(
        "player/<int:pk>/games/list/",
        RedirectView.as_view(
            pattern_name="roster-player-games-list", query_string=True, permanent=False
        ),
        name="passcheck-player-games-list-redirect",
    ),
    path(
        "transfer/list/",
        RedirectView.as_view(
            pattern_name="roster-transfer-list", query_string=True, permanent=False
        ),
        name="passcheck-transfer-list-redirect",
    ),
]
