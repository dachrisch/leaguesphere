"""Team application pages of a gameday (#3251).

Three entry points:

- ``TeamApplicationView``: signed-in team managers (team manager / team
  account grant on the team) apply or withdraw for their team.
- ``ApplicationLinkView``: the organizer's shareable link -- anyone may pick a
  league team and apply, no account needed (the trade-off accepted in #3251).
- ``GamedayApplicationManagementView``: the organizer's FIFO applicant list and
  the link's generate/regenerate/revoke controls (same ``gameday.edit`` gate as
  the other staff gameday pages).

Kept out of ``gamedays/views.py`` (size budget); the views themselves stay thin,
the rules live in ``gamedays/service/team_application_service.py``.
"""

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views import View

from core.authz import can
from core.authz.errors import REFUSED_DETAIL
from core.authz.views import CanRequiredMixin, actor_for
from gamedays.constants import (
    LEAGUE_GAMEDAY_APPLICATIONS,
    LEAGUE_GAMEDAY_APPLY,
    LEAGUE_GAMEDAY_APPLY_LINK,
)
from gamedays.models import Gameday, Team, TeamApplication
from gamedays.service import team_application_panel
from gamedays.service import team_application_service as service


def _gameday(pk):
    return get_object_or_404(Gameday.objects.select_related("league", "season"), pk=pk)


def _window_context(gameday) -> dict:
    state = service.window_state(gameday)
    return {
        "gameday": gameday,
        "state": state,
        "is_open": state == service.OPEN,
        "opens_at": gameday.application_opens_at,
        "closes_at": gameday.application_closes_at,
    }


class TeamApplicationView(LoginRequiredMixin, View):
    """The signed-in team manager's apply/withdraw page.

    Self-service: it changes only the applicant team's own application. The
    signed-in user's membership and ``roster.edit`` right on that team is
    checked in ``post()`` (``can(actor, "roster.edit", team, gameday.league)``),
    and ``get()`` lists only ``team_application_panel.manageable_teams``.
    """

    self_service = True
    template_name = "gamedays/team_application.html"

    def get(self, request, pk):
        gameday = _gameday(pk)
        context = _window_context(gameday)
        context["my_teams"] = team_application_panel.manageable_teams(request, gameday)
        return render(request, self.template_name, context)

    def post(self, request, pk):
        gameday = _gameday(pk)
        team = get_object_or_404(Team, pk=request.POST.get("team"))
        actor, _league = actor_for(request)
        if not can(actor, "roster.edit", team, gameday.league):
            raise PermissionDenied(REFUSED_DETAIL)
        try:
            if request.POST.get("action") == "withdraw":
                service.withdraw(gameday, team)
                messages.success(request, _("gamedays.applications.withdrawn_message"))
            else:
                service.apply(gameday, team, user=request.user)
                messages.success(request, _("gamedays.applications.applied_message"))
        except service.TeamApplicationError as error:
            messages.error(request, str(error))
        return redirect(reverse(LEAGUE_GAMEDAY_APPLY, kwargs={"pk": gameday.pk}))


class ApplicationLinkView(View):
    """The shareable link: apply for a league team without an account.

    Self-service: anyone holding a valid token acts on that gameday's
    application list, and the request grants nothing -- the organizer reviews
    every application. The token/link (usable, not revoked or expired, window
    open) is checked in ``_link()`` via ``service.link_for_token`` before any
    team is read or written.
    """

    self_service = True
    template_name = "gamedays/team_application_link.html"

    def _link(self, token):
        link = service.link_for_token(token)
        if link is None:
            raise Http404
        return link

    def get(self, request, token):
        link = self._link(token)
        context = _window_context(link.gameday)
        context.update(
            token=token,
            teams=service.eligible_team_queryset(link.gameday),
            applied=service.applied_team_ids(link.gameday),
        )
        return render(request, self.template_name, context)

    def post(self, request, token):
        link = self._link(token)
        gameday = link.gameday
        team = get_object_or_404(Team, pk=request.POST.get("team"))
        try:
            service.apply(gameday, team, source=TeamApplication.SOURCE_LINK)
            messages.success(request, _("gamedays.applications.applied_message"))
        except service.TeamApplicationError as error:
            messages.error(request, str(error))
        return redirect(reverse(LEAGUE_GAMEDAY_APPLY_LINK, kwargs={"token": token}))


class GamedayApplicationManagementView(CanRequiredMixin, View):
    """The organizer's applicant list (FIFO) and application-link controls."""

    can_action = "gameday.edit"
    template_name = "gamedays/gameday_applications.html"

    def get_can_object(self):
        return get_object_or_404(Gameday, pk=self.kwargs["pk"])

    def legacy_check(self) -> bool:
        return self.request.user.is_staff

    def get(self, request, pk):
        return render(request, self.template_name, self._context(request, pk))

    def post(self, request, pk):
        gameday = _gameday(pk)
        action = request.POST.get("action")
        new_link_url = None
        if action == "revoke":
            service.revoke_link(gameday)
            messages.success(request, _("gamedays.applications.link_revoked_message"))
        elif action == "generate":
            _link, token = service.create_or_regenerate_link(gameday, request.user)
            new_link_url = request.build_absolute_uri(
                reverse(LEAGUE_GAMEDAY_APPLY_LINK, kwargs={"token": token})
            )
            messages.success(request, _("gamedays.applications.link_created_message"))
        context = self._context(request, pk)
        context["new_link_url"] = new_link_url
        return render(request, self.template_name, context)

    def _context(self, request, pk):
        gameday = _gameday(pk)
        link = getattr(gameday, "application_link", None)
        context = _window_context(gameday)
        context.update(
            applications=service.applications(gameday),
            link=link,
            link_usable=bool(link and link.is_usable and context["is_open"]),
            management_url=reverse(
                LEAGUE_GAMEDAY_APPLICATIONS, kwargs={"pk": gameday.pk}
            ),
        )
        return context
