"""Passcheck's own routes: the verification surface.

Phase R2 moved roster management to ``/roster/…`` and left 302 redirects for the
old management paths so bookmarks kept working during the alpha. Phase C removed
those redirects (owner decision 2026-12-13): the alpha rollback is over, the old
paths are gone, and nothing links them any more.

What stays is verification: the React app's home page, the team picker and the
"no team for this account" page.
"""

from django.urls import path
from django.views.generic import TemplateView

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
]
