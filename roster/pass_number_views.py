"""Pass-number request, inbox and decision (plan Phase 9).

Split from ``roster/views.py`` to keep that module inside the source-size
budget; the URLs point here directly. The workflow itself lives in
``roster/service/pass_number_service.py`` - these are the pages around it:
the player's request/direct-edit page, the league inbox and the decision page.
"""

from django.contrib import messages
from django.contrib.auth.mixins import UserPassesTestMixin
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.translation import gettext
from django.views import View
from django.views.generic import ListView

from gamedays.service.season import current_league_ids
from roster.constants import ROSTER_PASS_NUMBER_LIST
from roster.forms import PassNumberDecisionForm, PassNumberForm
from roster.models import PassNumberChangeRequest, Playerlist
from roster.service.pass_number_service import PassNumberError, PassNumberService
from roster.service.roster_authz import (
    roster_edit_allowed,
    roster_league_edit_allowed,
)
from roster.gates import RosterEditGate, RosterReadGate, RowTeamObjectMixin
from roster.views import roster_url


class PassNumberView(UserPassesTestMixin, RowTeamObjectMixin, RosterEditGate, View):
    """One roster row's pass number: request it, or edit it directly.

    A Liga-Admin (``roster.edit`` at league scope) edits the number directly;
    everybody else with ``roster.edit`` on the team asks the league for it.
    """

    template_name = "roster/pass_number_form.html"

    def test_func(self):
        if not hasattr(self, "_test_func_answer"):
            self.playerlist = get_object_or_404(
                Playerlist.objects.select_related("player__person", "team__club"),
                pk=self.kwargs.get("pk"),
            )
            self._test_func_answer = roster_edit_allowed(self.request, self.playerlist)
        return self._test_func_answer

    def league(self):
        return min(current_league_ids(self.playerlist.team_id), default=None)

    def direct(self):
        if not hasattr(self, "_direct"):
            self._direct = roster_league_edit_allowed(self.request, self.league())
        return self._direct

    def pending(self):
        return PassNumberService.pending_for(self.playerlist.player)

    def season_id(self):
        return self.kwargs.get("season_id") or self.playerlist.season_id

    def render_page(self, request, form):
        return render(
            request,
            self.template_name,
            {
                "object": self.playerlist,
                "form": form,
                "direct": self.direct(),
                "pending": self.pending(),
                "cancel_url": roster_url(self.playerlist.team, self.season_id()),
            },
        )

    def form_initial(self):
        player = self.playerlist.player
        initial = {
            "current_pass_number": str(player.pass_number),
            "foreigner_marker": player.foreigner_marker,
            "has_youth_pass": player.has_youth_pass,
        }
        if self.direct():
            initial["new_number"] = player.pass_number
        return initial

    def get(self, request, *args, **kwargs):
        return self.render_page(
            request, PassNumberForm(direct=self.direct(), initial=self.form_initial())
        )

    def post(self, request, *args, **kwargs):
        form = PassNumberForm(
            request.POST, direct=self.direct(), initial=self.form_initial()
        )
        if form.is_valid():
            service = PassNumberService()
            try:
                if self.direct():
                    service.direct_edit(
                        self.playerlist,
                        form.cleaned_data["new_number"],
                        request.user,
                        form.cleaned_data["note"],
                        foreigner_marker=bool(
                            form.cleaned_data.get("foreigner_marker")
                        ),
                        has_youth_pass=bool(form.cleaned_data.get("has_youth_pass")),
                    )
                    messages.success(request, gettext("Änderung gespeichert."))
                else:
                    service.request_change(
                        self.playerlist,
                        number=form.cleaned_data["new_number"],
                        foreigner_marker=bool(
                            form.cleaned_data.get("foreigner_marker")
                        ),
                        has_youth_pass=bool(form.cleaned_data.get("has_youth_pass")),
                        note=form.cleaned_data["note"],
                        actor=request.user,
                    )
                    messages.success(request, gettext("Änderungsantrag gestellt."))
            except PassNumberError as error:
                form.add_error(None, str(error))
                return self.render_page(request, form)
            return redirect(roster_url(self.playerlist.team, self.season_id()))
        return self.render_page(request, form)


class PassNumberInboxView(RosterReadGate, ListView):
    """The league inbox of pass-number requests, with status tabs."""

    model = PassNumberChangeRequest
    template_name = "roster/pass_number_list.html"

    STATUS_TABS = ("pending", "approved", "rejected", "all")

    def status(self):
        status = self.kwargs.get("status", "pending")
        return status if status in self.STATUS_TABS else "pending"

    def get_queryset(self):
        queryset = super().get_queryset()
        if self.status() != "all":
            queryset = queryset.filter(status=self.status())
        return queryset.select_related(
            "player__person", "playerlist", "requested_by", "decided_by"
        ).order_by("-pk")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["status"] = self.status()
        context["status_tabs"] = self.STATUS_TABS
        context["status_url_name"] = "roster-pass-number-status"
        rows = list(context["object_list"])
        # The decide link follows the league scope, not the page: one lookup
        # per distinct team (not per row), so the inbox stays flat.
        newest_team = {}
        for player_id, team_id in (
            Playerlist.objects.filter(player_id__in={row.player_id for row in rows})
            .order_by("player_id", "-pk")
            .values_list("player_id", "team_id")
        ):
            newest_team.setdefault(player_id, team_id)
        leagues = {}

        def league_of(team_id):
            if team_id not in leagues:
                leagues[team_id] = min(current_league_ids(team_id), default=None)
            return leagues[team_id]

        for row in rows:
            row.can_decide = row.status == "pending" and roster_league_edit_allowed(
                self.request, league_of(newest_team.get(row.player_id))
            )
        return context


class PassNumberDecideView(UserPassesTestMixin, RosterEditGate, View):
    """Approve or reject one pending request (league scope).

    The gate stays object-less on purpose: ``test_func`` is the league decision
    (``roster_league_edit_allowed``), so a team-scoped grant must not open it.
    """

    template_name = "roster/pass_number_decide.html"

    def get_request_row(self) -> PassNumberChangeRequest:
        if not hasattr(self, "_request_row"):
            self._request_row = get_object_or_404(
                PassNumberChangeRequest.objects.select_related(
                    "player__person", "playerlist", "requested_by", "decided_by"
                ),
                pk=self.kwargs.get("pk"),
            )
        return self._request_row

    def league(self):
        newest = (
            Playerlist.objects.filter(player_id=self.get_request_row().player_id)
            .order_by("-pk")
            .first()
        )
        if newest is None:
            return None
        return min(current_league_ids(newest.team_id), default=None)

    def test_func(self):
        return roster_league_edit_allowed(self.request, self.league())

    def render_page(self, request, form):
        return render(
            request,
            self.template_name,
            {
                "object": self.get_request_row(),
                "form": form,
                "cancel_url": reverse(ROSTER_PASS_NUMBER_LIST),
            },
        )

    def get(self, request, *args, **kwargs):
        return self.render_page(request, PassNumberDecisionForm())

    def post(self, request, *args, **kwargs):
        row = self.get_request_row()
        form = PassNumberDecisionForm(request.POST)
        if form.is_valid():
            try:
                PassNumberService().decide(
                    row,
                    request.user,
                    form.cleaned_data["decision"] == "approve",
                    form.cleaned_data["note"],
                )
            except PassNumberError as error:
                messages.error(request, str(error))
            else:
                messages.success(request, gettext("Antrag entschieden."))
            return redirect(reverse(ROSTER_PASS_NUMBER_LIST))
        return self.render_page(request, form)
