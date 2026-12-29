"""League and team role management pages (R4-1; R40, R66, D17).

``/access/people/`` lists the leagues and teams whose roles the user manages;
``/access/people/league/<id>/`` and ``/access/people/team/<id>/`` show who holds
which preset or single action there, grant one (presets first, single actions
as "advanced") and revoke one. The rules are the kernel's (``access.service.roles``).

**Area ``people`` (D33).** Each page is decided on ``people.manage`` over its
league or team through the rollout switch. Nobody manages roles in the app
today (grants come from ``seed_roles`` and are read-only in the Django admin),
so the legacy answer is "no": with the area *off* or in *shadow* the pages
refuse everyone, and only *on* lets the kernel decide. Nothing that exists
changes while the area is *off*.
"""

import logging

from django.conf import settings
from django.contrib import messages
from django.core.mail import EmailMultiAlternatives
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.http import HttpResponseRedirect
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.template.loader import render_to_string
from django.utils import translation
from django.utils.translation import gettext as _
from django.views.generic import TemplateView

from access.service import invitations, join, roles
from core.authz import decide
from core.authz.errors import REFUSED_DETAIL
from core.authz.views import CanRequiredMixin, actor_for
from gamedays.models import Club, League, Team

ACTION = "people.manage"
logger = logging.getLogger(__name__)


def _nobody_today() -> bool:
    """The legacy rule: no in-app role management exists before the area is on."""
    return False


class _ScopeRolesView(CanRequiredMixin, TemplateView):
    """Shared GET/POST of the league and team pages."""

    can_action = "people.manage"
    template_name = "access/roles_scope.html"
    model = None
    kind = ""

    def legacy_check(self) -> bool:
        return _nobody_today()

    def get_can_object(self):
        # the mixin calls this once, before the view
        self.scope = get_object_or_404(self.model, pk=self.kwargs["pk"])
        return self.scope

    def get_context_data(self, **kwargs):
        actor, _unused = actor_for(self.request)
        presets, single_actions = roles.options(actor, self.scope)
        return super().get_context_data(
            scope=self.scope,
            grants=roles.grants_in(actor, self.scope),
            presets=presets,
            single_actions=single_actions,
            invitations=[
                (inv, roles.label_of(inv.preset, inv.action))
                for inv in invitations.pending_in(self.scope)
            ],
            form_url=self.url(),
            **kwargs,
        )

    def post(self, request, *args, **kwargs):
        actor, _unused = actor_for(request)
        try:
            if "invite" in request.POST or "regenerate" in request.POST:
                return self._invite(request, actor)
            if "join_create" in request.POST and self.kind == "team":
                return self._join_link(request, actor)
            if "join_revoke" in request.POST and self.kind == "team":
                join.revoke(actor, self.scope, _int(request.POST["join_revoke"]))
                messages.success(request, _("access.roles.join_link_withdrawn"))
                return HttpResponseRedirect(self.url(), status=303)
            if "withdraw" in request.POST:
                row = invitations.withdraw(
                    actor, self.scope, _int(request.POST["withdraw"])
                )
                messages.success(
                    request,
                    _("access.roles.invitation_withdrawn") % {"email": row.email},
                )
            elif "revoke" in request.POST:
                row = roles.revoke(actor, self.scope, _int(request.POST["revoke"]))
                messages.success(
                    request,
                    _("access.roles.revoked")
                    % {
                        "role": roles.label_of(row.preset, row.action),
                        "user": row.user.username,
                    },
                )
            else:
                row = roles.grant(
                    actor,
                    self.scope,
                    request.POST.get("user", ""),
                    request.POST.get("role", ""),
                )
                messages.success(
                    request,
                    _("access.roles.granted")
                    % {
                        "role": roles.label_of(row.preset, row.action),
                        "user": row.user.username,
                    },
                )
        except roles.RoleError as error:
            messages.error(request, str(error))
        return HttpResponseRedirect(self.url(), status=303)

    def _join_link(self, request, actor):
        """Create a team join link and show it with its QR code, once (R4-8)."""
        link, token = join.create(
            actor,
            self.scope,
            request.POST.get("role", ""),
            _hours(request.POST.get("hours")),
            _int(request.POST.get("max_uses")),
        )
        url = request.build_absolute_uri(
            # the token in the fragment: never sent to the server, so never logged
            reverse("access-join")
            + "#"
            + token
        )
        response = render(
            request,
            "access/join_link.html",
            {
                "link": link,
                "role_label": roles.label_of(link.preset, None),
                "url": url,
                "qr": join.qr_svg(url),
                "back_url": self.url(),
            },
        )
        response["Cache-Control"] = "no-store"  # the link is shown only now
        return response

    def _invite(self, request, actor):
        """Create or regenerate an invitation and show its link, once (R4-2)."""
        if "regenerate" in request.POST:
            row, token = invitations.regenerate(
                actor, self.scope, _int(request.POST["regenerate"])
            )
        else:
            row, token = invitations.create(
                actor,
                self.scope,
                request.POST.get("email", ""),
                request.POST.get("role", ""),
            )
        link = request.build_absolute_uri(
            # the token in the fragment: never sent to the server, so never logged
            reverse("access-invite")
            + "#"
            + token
        )
        email_sent = _send_invitation_email(
            row, roles.label_of(row.preset, row.action), link
        )
        response = render(
            request,
            "access/invite_link.html",
            {
                "invitation": row,
                "role_label": roles.label_of(row.preset, row.action),
                "link": link,
                "back_url": self.url(),
                "email_sent": email_sent,
            },
        )
        response["Cache-Control"] = "no-store"  # the link is shown only now
        return response


def _send_invitation_email(invitation, role_label: str, link: str):
    """Send the invitation link directly (D7); ``None`` when email is disabled."""
    if not settings.NOTIFICATIONS_EMAIL_ENABLED:
        return None
    with translation.override("de"):
        subject = _("access.invitations.email_subject")
        context = {
            "title": subject,
            "body": _("access.invitations.email_body") % {"role": role_label},
            "action_url": link,
            "action_label": _("access.invitations.email_action"),
            "settings_url": "",
            "settings_label": "",
            "reason": _("access.invitations.email_reason"),
        }
        text_body = render_to_string("notifications/email/base.txt", context)
        html_body = render_to_string("notifications/email/base.html", context)
    message = EmailMultiAlternatives(
        subject=subject,
        body=text_body,
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=[invitation.email],
        reply_to=(
            [settings.NOTIFICATIONS_REPLY_TO]
            if getattr(settings, "NOTIFICATIONS_REPLY_TO", "")
            else None
        ),
    )
    message.attach_alternative(html_body, "text/html")
    try:
        message.send(fail_silently=False)
    except Exception as error:  # the admin sees the failure; never log the link
        logger.warning(
            "access invitation email failed invitation=%s error=%s",
            invitation.pk,
            type(error).__name__,
        )
        return False
    return True


def _hours(value) -> int:
    """A join link's validity in hours: empty is the default (0), anything
    else must be a whole number (a word is refused, not read as 48 h)."""
    value = (value or "").strip()
    if not value:
        return 0
    if not value.isdigit():
        raise roles.RoleError(_("access.roles.hours_invalid"))
    return int(value)


def _int(value) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


class LeagueRolesView(_ScopeRolesView):
    """Roles in one league: league admins, co-admins, single actions, and the
    teams of its current season (D10), each linking to its team page."""

    model = League
    kind = "league"

    def url(self):
        return reverse("access-roles-league", kwargs={"pk": self.scope.pk})

    def get_context_data(self, **kwargs):
        teams = roles.teams_of(self.scope)
        holders = roles.holder_counts(team.pk for team in teams)
        for team in teams:
            team.holders = holders.get(team.pk, 0)
        clubs = {}
        for team in teams:
            if team.club_id:
                clubs[team.club_id] = team.club
        return super().get_context_data(
            kind="league",
            teams=teams,
            clubs=sorted(clubs.values(), key=lambda club: club.name),
            **kwargs,
        )


class ClubRolesView(_ScopeRolesView):
    """Roles in one club: club managers and their single actions."""

    model = Club
    kind = "club"

    def url(self):
        return reverse("access-roles-club", kwargs={"pk": self.scope.pk})

    def get_context_data(self, **kwargs):
        return super().get_context_data(kind="club", **kwargs)


class TeamRolesView(_ScopeRolesView):
    """Roles in one team: team managers, scorekeepers, the seeded team account
    (``TEAM_ACCOUNT``, D42) and single actions."""

    model = Team
    kind = "team"

    def url(self):
        return reverse("access-roles-team", kwargs={"pk": self.scope.pk})

    def get_context_data(self, **kwargs):
        actor, _unused = actor_for(self.request)
        return super().get_context_data(
            kind="team",
            join_links=[
                {"link": link, "label": roles.label_of(link.preset, None)}
                for link in join.active_links(self.scope)
            ],
            join_presets=[
                (p, roles.label_of(p, None))
                for p in join.presets_for(actor, self.scope)
            ],
            join_hours=join.HOUR_CHOICES,
            **kwargs,
        )


class PeopleIndexView(CanRequiredMixin, TemplateView):
    """The leagues and teams whose roles the signed-in user manages.

    Decided on ``people.manage`` like the scope pages, but per listed league
    and team instead of once: the page has no single object, and an
    object-less check would only see the active league (D19). It lists each
    scope the switch lets through and refuses (403) when none is left, so
    with the area *off* it refuses everyone, like the scope pages.
    """

    can_action = "people.manage"
    template_name = "access/roles_index.html"

    def dispatch(self, request, *args, **kwargs):
        actor, _unused = actor_for(request)
        if actor.is_anonymous:
            return redirect_to_login(request.get_full_path())
        leagues, teams, clubs = roles.managed_scopes(actor)
        self.leagues = [
            lg
            for lg in leagues
            if decide(actor, ACTION, lg, None, legacy=_nobody_today)
        ]
        self.teams = [
            tm for tm in teams if decide(actor, ACTION, tm, None, legacy=_nobody_today)
        ]
        self.clubs = [
            club
            for club in clubs
            if decide(actor, ACTION, club, None, legacy=_nobody_today)
        ]
        if not (self.leagues or self.teams or self.clubs):
            raise PermissionDenied(REFUSED_DETAIL)
        # the per-scope decision above replaces the mixin's object-less one
        return TemplateView.dispatch(self, request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        query = (self.request.GET.get("q") or "").strip()
        leagues, teams, clubs = self.leagues, self.teams, self.clubs
        if query:
            needle = query.casefold()
            leagues = [lg for lg in leagues if needle in lg.name.casefold()]
            teams = [tm for tm in teams if needle in tm.name.casefold()]
            clubs = [club for club in clubs if needle in club.name.casefold()]
        return super().get_context_data(
            leagues=leagues,
            teams=teams,
            clubs=clubs,
            query=query,
            **kwargs,
        )
