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
from django.contrib.auth import get_user_model
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.core.mail import EmailMultiAlternatives
from django.http import HttpResponseRedirect
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.template.loader import render_to_string
from django.utils import translation
from django.utils.translation import gettext as _
from django.views.generic import TemplateView

from access.forms import GrantScopeForm
from access.service import invitations, join, role_admin, roles
from access.service.requests import area_on, requestable_scopes
from access.views.requests import file_request, request_form_context
from core.authz import can, decide
from core.authz.errors import REFUSED_DETAIL
from core.authz.views import CanRequiredMixin, actor_for
from gamedays.models import Association, Club, League, Team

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

    def get_can_league(self, league):
        # the scope object decides; another active league in the session must
        # not narrow a league, club or team roles page
        return None

    def get_context_data(self, **kwargs):
        actor, _unused = actor_for(self.request)
        presets, single_actions = roles.options(actor, self.scope)
        pending = (
            [] if self.kind == "association" else invitations.pending_in(self.scope)
        )
        return super().get_context_data(
            scope=self.scope,
            grants=roles.grants_in(actor, self.scope),
            presets=presets,
            single_actions=single_actions,
            invitations=[
                (inv, roles.label_of(inv.preset, inv.action)) for inv in pending
            ],
            form_url=self.url(),
            link_users=roles.manages_people(actor),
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
        actor, _unused = actor_for(self.request)
        teams = roles.teams_of(self.scope)
        holders = roles.holder_counts(team.pk for team in teams)
        for team in teams:
            team.holders = holders.get(team.pk, 0)
        clubs = {}
        for team in teams:
            if team.club_id:
                clubs[team.club_id] = team.club
        is_platform_admin = roles.manages_everywhere(actor)
        league_people = (
            roles.users_in_league(actor, self.scope) if is_platform_admin else []
        )
        return super().get_context_data(
            kind="league",
            teams=teams,
            clubs=sorted(clubs.values(), key=lambda club: club.name),
            league_people=league_people,
            is_platform_admin=is_platform_admin,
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


class AssociationRolesView(_ScopeRolesView):
    """Roles in one association: the Flag & Fun manager preset and single
    actions. A new page, so the kernel decides directly (no legacy fallback);
    only a platform ``people.manage`` holder or one on this association passes.
    Invitations and join links are not offered on association scope."""

    model = Association
    kind = "association"
    legacy_check = None

    def url(self):
        return reverse("access-roles-association", kwargs={"pk": self.scope.pk})

    def get_context_data(self, **kwargs):
        return super().get_context_data(kind="association", **kwargs)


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


class PlatformRolesView(CanRequiredMixin, TemplateView):
    """F5: the platform grants (``sys``) for a ``SYSTEM_ADMIN``.

    Decided like the inbox: the ``people`` area is *on* and the actor holds
    ``people.manage`` at platform scope (``SYSTEM_ADMIN``). Offers only the
    officials coordination preset; ``SYSTEM_ADMIN`` rows are listed read-only.
    """

    can_action = "people.manage"
    template_name = "access/platform_roles.html"

    def dispatch(self, request, *args, **kwargs):
        actor, _unused = actor_for(request)
        if actor.is_anonymous:
            return redirect_to_login(request.get_full_path())
        if not area_on(actor, None) or not roles.manages_everywhere(actor):
            raise PermissionDenied(REFUSED_DETAIL)
        self.actor = actor
        # the platform-scope gate above replaces the mixin's object-less one
        return TemplateView.dispatch(self, request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        return super().get_context_data(
            grants=roles.platform_grants_in(self.actor),
            presets=roles.platform_options(self.actor),
            form_url=reverse("access-roles-platform"),
            **kwargs,
        )

    def post(self, request, *args, **kwargs):
        actor, _unused = actor_for(request)
        try:
            if "revoke" in request.POST:
                row = roles.revoke_grant(
                    actor, _int(request.POST["revoke"]), scope_key="sys"
                )
                messages.success(
                    request,
                    _("access.roles.revoked")
                    % {
                        "role": roles.label_of(row.preset, row.action),
                        "user": row.user.username,
                    },
                )
            else:
                row = roles.grant_platform(
                    actor,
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
        return HttpResponseRedirect(reverse("access-roles-platform"), status=303)


class UserRolesView(CanRequiredMixin, TemplateView):
    """F5: the grants of one account across platform, leagues, clubs and teams
    (optional ``?league=<id>`` filter) that the signed-in role manager can
    manage. A ``SYSTEM_ADMIN`` sees and manages every grant; any other
    ``people.manage`` holder sees only the grants in the scopes they reach and
    gets a "Rolle vergeben" form limited to the roles they may grant there."""

    can_action = "people.manage"
    template_name = "access/user_roles.html"

    def dispatch(self, request, *args, **kwargs):
        actor, _unused = actor_for(request)
        if actor.is_anonymous:
            return redirect_to_login(request.get_full_path())
        if not area_on(actor, None) or not roles.manages_people(actor):
            raise PermissionDenied(REFUSED_DETAIL)
        self.actor = actor
        self.subject = get_object_or_404(get_user_model(), pk=kwargs["pk"])
        self.league = None
        league_id = request.GET.get("league", "")
        if str(league_id).isdigit():
            self.league = League.objects.filter(pk=int(league_id)).first()
        self.selected_grant_type = (request.GET.get("grant_type") or "").strip()
        self.selected_grant_scope = (request.GET.get("grant_scope") or "").strip()
        # the per-subject gate above replaces the mixin's object-less one
        return TemplateView.dispatch(self, request, *args, **kwargs)

    def url(self):
        url = reverse("access-roles-user", kwargs={"pk": self.subject.pk})
        if self.league is not None:
            url = f"{url}?league={self.league.pk}"
        return url

    def get_context_data(self, **kwargs):
        from access import impersonation

        catalog = role_admin.grant_catalog(self.actor)
        type_keys = [entry["key"] for entry in catalog]
        selected_type = (
            self.selected_grant_type
            if self.selected_grant_type in type_keys
            else (type_keys[0] if type_keys else "")
        )
        scopes = next(
            (entry["scopes"] for entry in catalog if entry["key"] == selected_type),
            [],
        )
        scope_keys = [scope["key"] for scope in scopes]
        selected_scope = (
            self.selected_grant_scope if self.selected_grant_scope in scope_keys else ""
        )
        role_presets, role_actions = (
            role_admin.scope_role_groups(self.actor, selected_scope)
            if selected_scope
            else ([], [])
        )
        selected_scope_label = next(
            (scope["label"] for scope in scopes if scope["key"] == selected_scope), ""
        )
        return super().get_context_data(
            subject=self.subject,
            league=self.league,
            grants=roles.grants_of(self.actor, self.subject, league=self.league),
            form_url=self.url(),
            base_url=reverse("access-roles-user", kwargs={"pk": self.subject.pk}),
            grant_catalog=catalog,
            selected_grant_type=selected_type,
            grant_scopes_for_type=scopes,
            selected_grant_scope=selected_scope,
            selected_grant_scope_label=selected_scope_label,
            grant_scope_form=GrantScopeForm(
                scopes=scopes, initial={"grant_scope": selected_scope}
            ),
            grant_role_presets=role_presets,
            grant_role_actions=role_actions,
            grant_role_options=list(role_presets) + list(role_actions),
            can_impersonate=impersonation.may_impersonate(self.actor)
            and impersonation.can_be_impersonated(
                self.subject, actor_user_id=self.actor.user_id
            ),
            **kwargs,
        )

    def _grant(self, actor, value: str):
        scope_key, sep, role_key = str(value or "").partition("|")
        if not sep or not role_key:
            raise roles.RoleError(_("access.roles.role_not_offered"))
        if scope_key == "platform":
            return roles.grant_platform(actor, self.subject.username, role_key)
        scope = role_admin.scope_by_key(scope_key)
        if scope is None or scope == "platform":
            raise roles.RoleError(_("access.roles.not_found"))
        return roles.grant(actor, scope, self.subject.username, role_key)

    def post(self, request, *args, **kwargs):
        actor, _unused = actor_for(request)
        try:
            if "revoke" in request.POST:
                row = roles.revoke_grant(
                    actor, _int(request.POST.get("revoke")), user_id=self.subject.pk
                )
                messages.success(
                    request,
                    _("access.roles.revoked")
                    % {
                        "role": roles.label_of(row.preset, row.action),
                        "user": row.user.username,
                    },
                )
            else:
                scope_key = str(request.POST.get("grant_scope", "")).strip()
                role_key = str(request.POST.get("grant_role", "")).strip()
                value = (
                    f"{scope_key}|{role_key}"
                    if scope_key and role_key
                    else request.POST.get("grant", "")
                )
                row = self._grant(actor, value)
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


class PeopleIndexView(CanRequiredMixin, TemplateView):
    """The roles page: request a missing right and manage the roles you can.

    Every signed-in account may open it while some league's ``people`` area is
    *on*: the request form (D44, the only place to file a request) is offered
    from the scopes the account can ask for. A role manager additionally gets
    the scopes they manage, decided per listed scope like before (D19); with
    no managed scope and no requestable scope the page refuses (403).
    """

    can_action = "people.manage"
    template_name = "access/roles_index.html"

    def dispatch(self, request, *args, **kwargs):
        actor, _unused = actor_for(request)
        if actor.is_anonymous:
            return redirect_to_login(request.get_full_path())
        self.actor = actor
        self.scopes = requestable_scopes(actor)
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
        # Associations have no league rollout row: the new page is decided by
        # the kernel directly (system admin or association people.manage).
        self.associations = [
            assoc
            for assoc in roles.managed_associations(actor)
            if can(actor, ACTION, assoc, None)
        ]
        self.manage_roles = bool(
            self.leagues or self.teams or self.clubs or self.associations
        )
        if not (self.manage_roles or self.scopes):
            raise PermissionDenied(REFUSED_DETAIL)
        self.platform = roles.manages_everywhere(actor)
        # the per-scope decision above replaces the mixin's object-less one
        return TemplateView.dispatch(self, request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        query = (self.request.GET.get("q") or "").strip()
        leagues, teams, clubs = self.leagues, self.teams, self.clubs
        associations = self.associations
        people = []
        if query and self.manage_roles:
            needle = query.casefold()
            leagues = [lg for lg in leagues if needle in lg.name.casefold()]
            # F5 follow-up: every role manager searches the scopes and people
            # their people.manage reaches (SYSTEM_ADMIN: everything)
            teams = role_admin.search_teams(self.actor, query)
            clubs = role_admin.search_clubs(self.actor, query)
            associations = role_admin.search_associations(self.actor, query)
            people = role_admin.search_people(self.actor, query)
        return super().get_context_data(
            leagues=leagues,
            teams=teams,
            clubs=clubs,
            associations=associations,
            people=people,
            platform=self.platform,
            query=query,
            manage_roles=self.manage_roles,
            **request_form_context(self.request, self.scopes),
            **kwargs,
        )

    def post(self, request, *args, **kwargs):
        actor, _unused = actor_for(request)
        file_request(actor, request)
        return HttpResponseRedirect(reverse("access-people"), status=303)
