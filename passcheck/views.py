"""Passcheck's remaining pages: the React app's home and the team picker.

All roster management views moved to ``roster.views`` in Phase R2; the old
``/passcheck/team|player/…`` paths redirect (``passcheck/urls.py``).
"""

from django.shortcuts import render
from django.utils.translation import gettext as _
from django.views import View
from django.views.generic import TemplateView

from gamedays.service.team_repository_service import TeamRepositoryService


class PasscheckView(TemplateView):
    template_name = "passcheck/index.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["i18n_strings"] = {
            "leaveConfirmation": _("passcheck.index.leave_confirmation"),
        }
        return context


class AllTeamListView(View):
    """Team picker for passcheck (``passcheck/team/all/list/``)."""

    template_name = "team/all_teams_list.html"

    def get(self, request, **kwargs):
        all_teams = TeamRepositoryService.get_all_teams()
        context = {
            "object_list": all_teams,
            "app": kwargs.get("app"),
        }
        return render(request, self.template_name, context)
