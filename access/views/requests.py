"""Access requests: "my access", the request form and the requests hub.

``/access/my/`` shows the signed-in user's grants and requests; own open
requests can be withdrawn there. Filing a request lives on ``/access/people/``
(R4-7; R70, D34, D44): the form offers the leagues whose ``people`` area is
*on* and the teams of their newest season, with the presets of D44, and a
refusal from 403 (``?action=<key>&scope=<scope_key>``, R6-6) prefills it.
``/requests/`` is the requests hub: it lists the open access requests the user
may decide, with approve and deny, and points to the open player transfers and
player change requests with their counts.

Both exist only while some league's ``people`` area is *on* (D33): before,
``/access/my/`` is a 404 and the hub refuses everyone, like the role pages.
"""

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponseRedirect
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views import View
from django.views.generic import TemplateView

from access import actions as catalogue
from access.service import request_hub
from access.service import requests as service
from access.service.roles import label_of
from core.authz.errors import REFUSED_DETAIL
from core.authz.views import CanRequiredMixin, actor_for
from gamedays.models import Club, League, Team

PER_PAGE = 25

PRESET_KEYS = (
    "TEAM_MANAGER",
    "CLUB_MANAGER",
    "SCOREKEEPER",
    "LEAGUE_ADMIN",
    "OFFICIALS_COORDINATOR",
)


def _preset_choices():
    return [(key, label_of(key, None)) for key in PRESET_KEYS]


def _held_label(held) -> str:
    if held.preset:
        return label_of(held.preset, None)
    return label_of(None, next(iter(held.actions)))


def _int(value) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _scope_names(held) -> dict:
    """``{"league:<id>": name, "club:<id>": name, "team:<id>": name}`` for the
    held grants. Three queries at most (none without a scoped grant)."""
    league_ids = {h.league_id for h in held if h.league_id}
    team_ids = {h.team_id for h in held if h.team_id}
    club_ids = {h.club_id for h in held if h.club_id}
    names = {}
    if league_ids:
        names.update(
            {
                f"league:{pk}": name
                for pk, name in League.objects.filter(pk__in=league_ids).values_list(
                    "pk", "name"
                )
            }
        )
    if team_ids:
        names.update(
            {
                f"team:{pk}": name
                for pk, name in Team.objects.filter(pk__in=team_ids).values_list(
                    "pk", "name"
                )
            }
        )
    if club_ids:
        names.update(
            {
                f"club:{pk}": name
                for pk, name in Club.objects.filter(pk__in=club_ids).values_list(
                    "pk", "name"
                )
            }
        )
    return names


def _scope_types(key: str) -> str:
    """The scope types a role can be requested in, space separated (the form's
    ``data-scope``, for the client-side filter; the server still decides)."""
    if key in catalogue.PRESETS:
        return " ".join(
            scope_type
            for scope_type, preset_keys in service.REQUESTABLE_PRESETS.items()
            if key in preset_keys
        )
    return " ".join(getattr(catalogue.ACTIONS.get(key), "scopes", ()))


def request_form_context(request, scopes) -> dict:
    """The request form's context for the people page."""
    prefill_action = request.GET.get("action", "")
    prefill_scope = request.GET.get("scope", "")
    # A valid default pair (UI review #3146): the first offered scope and
    # the first role that fits it, unless a 403 prefilled them.
    offered = [choice.key for _name, choices in scopes for choice in choices]
    offered.append("sys")
    selected_scope = prefill_scope if prefill_scope in offered else offered[0]
    scope_type = (
        "platform" if selected_scope == "sys" else selected_scope.partition(":")[0]
    )
    preset_choices = _preset_choices()
    selected_role = prefill_action or next(
        (
            key
            for key, _label in preset_choices
            if key in service.REQUESTABLE_PRESETS.get(scope_type, ())
        ),
        "",
    )
    return {
        "scopes": scopes,
        "presets": [(key, label, _scope_types(key)) for key, label in preset_choices],
        "prefill_action": prefill_action,
        "prefill_action_label": (
            label_of(None, prefill_action)
            if prefill_action in catalogue.ACTIONS
            else ""
        ),
        "prefill_action_scopes": (
            _scope_types(prefill_action) if prefill_action else ""
        ),
        "selected_scope": selected_scope,
        "selected_role": selected_role,
    }


def file_request(actor, request) -> None:
    """File the request posted by ``request_form``; errors become messages."""
    try:
        scope_key = request.POST.get("scope", "")
        offered = {
            choice.key
            for _name, choices in service.requestable_scopes(actor)
            for choice in choices
        } | {"sys"}
        if scope_key not in offered:  # only what the form offers (D44)
            raise service.RequestError(_("access.requests.scope_not_offered"))
        league, team, club = service.parse_scope_parts(scope_key)
        key = request.POST.get("role", "")
        target = service.target(key, league, team, club)
        service.file(actor, target, request.POST.get("reason", ""))
        messages.success(
            request,
            _("access.requests.filed")
            % {"role": label_of(target.preset, target.action)},
        )
    except service.RequestError as error:
        messages.error(request, str(error))


class AccessIndexView(View):
    """``/access/``: send signed-in users to their own access page; anonymous
    visitors are sent to the login with that page as the next URL.

    Public entry point: a safe redirect only, no data or state is exposed.
    """

    public_read = True

    def get(self, request, *args, **kwargs):
        target = reverse("access-my")
        if not request.user.is_authenticated:
            return redirect_to_login(target)
        return HttpResponseRedirect(target)


class MyAccessView(LoginRequiredMixin, TemplateView):
    """The user's own grants and requests; files and withdraws a request.

    Self-service (R3-1's check): it changes only the signed-in user's own
    requests. Filing grants nothing; ``access.service.requests.file`` checks the
    scope, the right and that the user does not hold it; withdrawing checks in
    ``withdraw()`` that the request is the user's own.
    """

    self_service = True
    template_name = "access/my_access.html"

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            actor, _unused = actor_for(request)
            if not service.area_on(actor, None):
                raise Http404("no access requests while the people area is off")
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        actor, _unused = actor_for(self.request)
        held, requests = service.mine(actor)
        return super().get_context_data(
            grants=[(_held_label(h), h) for h in held],
            scope_names=_scope_names(held),
            requests=[(row, label_of(row.preset, row.action)) for row in requests],
            **kwargs,
        )

    def post(self, request, *args, **kwargs):
        actor, _unused = actor_for(request)
        if "withdraw" in request.POST:
            try:
                service.withdraw(actor, _int(request.POST["withdraw"]))
                messages.success(request, _("access.requests.withdrawn"))
            except service.RequestError as error:
                messages.error(request, str(error))
        return HttpResponseRedirect(reverse("access-my"), status=303)


class InboxView(CanRequiredMixin, TemplateView):
    """The requests hub: open access requests plus the roster inbox links.

    Decided on ``people.manage`` per request, like the role index: a request
    shows only where its scope's ``people`` area is *on* and the user could
    grant the right (``access.service.requests.may_decide``). Without any such
    right the page refuses (403); with it, an empty hub is fine. The transfer
    and player-change counts are scoped to what the actor may act on.
    """

    can_action = "people.manage"
    template_name = "access/inbox.html"

    def dispatch(self, request, *args, **kwargs):
        actor, _unused = actor_for(request)
        if actor.is_anonymous:
            return redirect_to_login(request.get_full_path())
        if not service.area_on(actor, None) or not service.manages_people(actor):
            raise PermissionDenied(REFUSED_DETAIL)
        self.actor = actor
        # the per-request decision replaces the mixin's object-less one
        return TemplateView.dispatch(self, request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        # paginated in the database, decided per page (constant queries)
        page = service.inbox_page(self.actor, self.request.GET.get("page"), PER_PAGE)
        return super().get_context_data(
            rows=[(row, label_of(row.preset, row.action)) for row in page],
            page=page,
            counts=request_hub.counts(self.actor),
            **kwargs,
        )

    def post(self, request, *args, **kwargs):
        approve = "approve" in request.POST
        pk = _int(request.POST.get("approve") or request.POST.get("deny"))
        try:
            row = service.decide(self.actor, pk, approve, request.POST.get("note", ""))
            verb = (
                _("access.requests.approved_verb")
                if approve
                else _("access.requests.denied_verb")
            )
            messages.success(
                request,
                _("access.requests.decided")
                % {"requester": row.requester.username, "decision": verb},
            )
        except service.RequestError as error:
            messages.error(request, str(error))
        return HttpResponseRedirect(reverse("requests-inbox"), status=303)
