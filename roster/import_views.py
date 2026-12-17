"""The roster import preview/apply view (plan Phase 10)."""

from django.contrib import messages
from django.contrib.auth.mixins import UserPassesTestMixin
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.translation import gettext
from django.views import View

from gamedays.models import Season, Team
from roster.constants import ROSTER_LIST_FOR_SEASON
from roster.service.import_service import (
    ImportNotConfigured,
    RosterImportService,
    get_import_adapter,
)
from roster.service.roster_authz import roster_team_edit_allowed
from roster.gates import RosterEditGate, TeamObjectMixin


class RosterImportView(UserPassesTestMixin, TeamObjectMixin, RosterEditGate, View):
    """Preview an adapter's rows and import the selected new ones."""

    template_name = "roster/import_preview.html"

    def test_func(self):
        self.team = get_object_or_404(Team, pk=self.kwargs["pk"])
        self.season = get_object_or_404(Season, pk=self.kwargs["season_id"])
        return roster_team_edit_allowed(self.request, self.team)

    def base_context(self):
        return {
            "pk": self.team.pk,
            "team": self.team,
            "season": self.season,
        }

    def preview_or_unavailable(self, request):
        adapter = get_import_adapter()
        try:
            preview = RosterImportService.preview(
                self.team, self.season, adapter=adapter
            )
        except ImportNotConfigured:
            return render(
                request,
                self.template_name,
                {**self.base_context(), "unavailable": True},
            )
        return preview

    def get(self, request, *args, **kwargs):
        result = self.preview_or_unavailable(request)
        if hasattr(result, "status_code"):
            return result
        return render(
            request,
            self.template_name,
            {**self.base_context(), "unavailable": False, "preview": result},
        )

    def post(self, request, *args, **kwargs):
        preview = self.preview_or_unavailable(request)
        if hasattr(preview, "status_code"):
            return preview
        selected = set(request.POST.getlist("selected"))
        chosen = [
            item.row
            for item in preview.rows
            if not item.exists and item.row.pass_number in selected
        ]
        if not chosen:
            messages.warning(
                request,
                gettext("Bitte mindestens einen neuen Spieler auswählen."),
            )
            return render(
                request,
                self.template_name,
                {**self.base_context(), "unavailable": False, "preview": preview},
            )
        result = RosterImportService.apply(
            self.team, self.season, chosen, actor=request.user
        )
        messages.success(
            request,
            gettext("%(created)s Spieler importiert.") % {"created": result["created"]},
        )
        return redirect(
            reverse(
                ROSTER_LIST_FOR_SEASON,
                kwargs={"pk": self.team.pk, "season_id": self.season.pk},
            )
        )
