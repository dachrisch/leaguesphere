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

**Accepted trade-off (shareable link).** The token travels in the URL *path*,
so it is written to server access logs. The link is revocable, expires with the
gameday's application window, can be regenerated at any time and grants nothing
by itself (the organizer reviews every application), which is why #3251 keeps
the path-token flow. Moving the token into the fragment (as ``access.JoinLink``
does, so no request carries it) is an explicit deferred follow-up; it needs the
page's script to post the token on every later step.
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


def _posted_team(request):
    """The team of a POST, or 404 for a malformed/unknown id.

    ``get_object_or_404(Team, pk="abc")`` lets the field's ValueError escape as
    a 500; checking the shape first keeps a bad form post a clean 404.

    ``isdecimal()``, not ``isdigit()``: the latter is also True for superscript
    digits such as '²' that ``int()`` (and so the PK field) rejects with a
    ValueError. Every string ``isdecimal()`` accepts is also parsed by
    ``int()`` (including non-ASCII digits like '٣'), so no ValueError can get
    past it.
    """
    raw = request.POST.get("team")
    if not str(raw or "").isdecimal():
        raise Http404("unknown team")
    return get_object_or_404(Team, pk=raw)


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
        team = _posted_team(request)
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
    every application. ``_link()`` checks only the token/link itself (usable,
    not revoked or expired) via ``service.link_for_token``. The application
    window is deliberately checked separately: ``get()`` still renders the form
    when the window is closed, while ``post()`` is refused by ``apply()``'s
    ``_check_window``.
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
        team = _posted_team(request)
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
            # the window only gates applying; an active link can be revoked
            # (and regenerated) whatever the window state is
            link_usable=bool(link and link.is_usable),
            management_url=reverse(
                LEAGUE_GAMEDAY_APPLICATIONS, kwargs={"pk": gameday.pk}
            ),
        )
        return context
