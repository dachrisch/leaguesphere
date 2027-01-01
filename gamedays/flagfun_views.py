"""Flag & Fun tournament registration pages (#3134).

Thin server-rendered views over ``gamedays.service.flagfun_service``:
a signed-in overview of registrations the actor may manage (or created), a
create/edit form with dynamic additional-team/referee rows, a POST-only
withdraw and the association management overview. Permission checks,
validation, writes and analytics live in the service; officials options come
through the ``officials_hooks`` accessor (never an import of ``officials``).
"""

from __future__ import annotations

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db.models import Prefetch, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _
from django.views import View
from django.views.decorators.http import require_GET, require_POST

from core.authz import scopes_for
from core.authz.errors import REFUSED_DETAIL
from core.authz.views import CanRequiredMixin, actor_for
from gamedays.constants import FLAGFUN_INDEX
from gamedays.flagfun_forms import (
    FlagFunCreateForm,
    FlagFunEditForm,
    association_label,
)
from gamedays.models import (
    Association,
    FlagFunRegistration,
    FlagFunRegistrationReferee,
    FlagFunRegistrationTeam,
)
from gamedays.service import officials_hooks
from gamedays.service import flagfun_service as service

INDEX_TEMPLATE = "gamedays/flagfun/index.html"
FORM_TEMPLATE = "gamedays/flagfun/form.html"
ASSOCIATION_TEMPLATE = "gamedays/flagfun/association.html"


def _registration_queryset():
    return FlagFunRegistration.objects.select_related(
        "team", "team__club", "team__association", "association", "created_by"
    ).prefetch_related(
        Prefetch(
            "additional_teams",
            queryset=FlagFunRegistrationTeam.objects.select_related("team").order_by(
                "pk"
            ),
        ),
        Prefetch(
            "additional_referees",
            queryset=FlagFunRegistrationReferee.objects.order_by("pk"),
        ),
    )


def _load_registration(pk):
    return get_object_or_404(_registration_queryset(), pk=pk)


def _official_options_for(registration=None):
    """The officials select options and id->name snapshot from the hook.

    On edit, an existing known official that the hook no longer lists keeps a
    select option with its stored snapshot so the row is not silently lost.
    """
    options = list(officials_hooks.flagfun_official_options())
    names = {int(option["id"]): str(option["name"]) for option in options}
    if registration is not None:
        known_ids = set(names)
        for row in registration.additional_referees.all():
            if row.official_id and row.official_id not in known_ids:
                fallback = row.name or f"#{row.official_id}"
                options.append({"id": row.official_id, "name": fallback})
                names.setdefault(row.official_id, fallback)
                known_ids.add(row.official_id)
    return options, names


def _team_association_data(teams):
    return {
        str(team.pk): {
            "association_id": team.association_id,
            "label": (
                association_label(team.association)
                if team.association_id is not None
                else ""
            ),
        }
        for team in teams
    }


def _render_form(request, form, *, is_edit, registration=None, selected_team=None):
    if is_edit and registration is not None:
        readonly_team = registration.team
        readonly_association = registration.association
    else:
        readonly_team = None
        readonly_association = (
            selected_team.association
            if selected_team is not None and selected_team.association_id is not None
            else None
        )
    team_association_data = {}
    if not is_edit and getattr(form, "teams", None):
        team_association_data = _team_association_data(list(form.teams.values()))
    context = {
        "form": form,
        "is_edit": is_edit,
        "registration": registration,
        "readonly_team": readonly_team,
        "readonly_association": readonly_association,
        "selected_team": selected_team,
        "team_association_data": team_association_data,
        "official_options": form.official_options,
        "tournament_name_suggestions": service.tournament_name_suggestions(),
        "cancel_url": reverse(FLAGFUN_INDEX),
    }
    return render(request, FORM_TEMPLATE, context)


class FlagFunIndexView(LoginRequiredMixin, View):
    """The signed-in actor's Flag & Fun registrations.

    Self-service: lists only active registrations of teams the actor may
    register for (``flagfun.register``) and registrations the actor created;
    every write still re-checks ownership/management in the service.
    """

    self_service = True
    template_name = INDEX_TEMPLATE

    def get(self, request):
        actor, _unused = actor_for(request)
        teams = list(service.manageable_teams(actor))
        team_ids = [team.pk for team in teams]
        queryset = FlagFunRegistration.objects.active()
        if team_ids:
            queryset = queryset.filter(
                Q(team_id__in=team_ids) | Q(created_by_id=request.user.pk)
            )
        else:
            queryset = queryset.filter(created_by_id=request.user.pk)
        queryset = (
            queryset.select_related(
                "team",
                "team__club",
                "team__association",
                "association",
                "created_by",
            )
            .prefetch_related(
                Prefetch(
                    "additional_teams",
                    queryset=FlagFunRegistrationTeam.objects.select_related(
                        "team"
                    ).order_by("pk"),
                ),
                Prefetch(
                    "additional_referees",
                    queryset=FlagFunRegistrationReferee.objects.order_by("pk"),
                ),
            )
            .order_by("-date_from", "-created_at", "-pk")
        )
        entries = [
            {
                "registration": registration,
                "can_edit": service.can_edit_registration(actor, registration),
                "can_withdraw": service.can_withdraw_registration(actor, registration),
            }
            for registration in queryset
        ]
        manage_scopes = scopes_for(actor, "flagfun.manage")
        if manage_scopes.platform:
            associations = list(Association.objects.order_by("name", "pk"))
        elif manage_scopes.association_ids:
            associations = list(
                Association.objects.filter(
                    pk__in=manage_scopes.association_ids
                ).order_by("name", "pk")
            )
        else:
            associations = []
        return render(
            request,
            self.template_name,
            {
                "entries": entries,
                "manageable_teams": teams,
                "has_manageable_teams": bool(teams),
                "associations": associations,
            },
        )


class FlagFunCreateView(LoginRequiredMixin, View):
    """Create a Flag & Fun registration for a manageable team.

    Self-service: the actor may register only a team they hold
    ``flagfun.register`` on; the view limits the team selector to
    ``manageable_teams`` and re-checks any posted team before the write.
    """

    self_service = True

    def _teams(self, actor):
        return list(service.manageable_teams(actor))

    def _associations(self, actor):
        scopes = scopes_for(actor, "flagfun.manage")
        queryset = Association.objects.order_by("name", "pk")
        if scopes.platform:
            return list(queryset)
        if scopes.association_ids:
            return list(queryset.filter(pk__in=scopes.association_ids))
        return []

    def _official_options(self):
        return _official_options_for()

    def _selected_team(self, teams, raw_value):
        raw = str(raw_value or "").strip()
        return {str(team.pk): team for team in teams}.get(raw)

    def get(self, request):
        actor, _unused = actor_for(request)
        teams = self._teams(actor)
        if not teams:
            raise PermissionDenied(REFUSED_DETAIL)
        selected_team = self._selected_team(teams, request.GET.get("team"))
        options, _names = self._official_options()
        form = FlagFunCreateForm(
            teams=teams,
            associations=self._associations(actor),
            initial_team=selected_team,
            official_options=options,
        )
        return _render_form(request, form, is_edit=False, selected_team=selected_team)

    def post(self, request):
        actor, _unused = actor_for(request)
        teams = self._teams(actor)
        if not teams:
            raise PermissionDenied(REFUSED_DETAIL)
        team_ids = {str(team.pk) for team in teams}
        raw_team = str(request.POST.get("team") or "").strip()
        if raw_team and raw_team not in team_ids:
            raise PermissionDenied(REFUSED_DETAIL)
        selected_team = self._selected_team(teams, raw_team)
        options, _names = self._official_options()
        form = FlagFunCreateForm(
            request.POST,
            teams=teams,
            associations=self._associations(actor),
            official_options=options,
        )
        if form.is_valid():
            cleaned = form.cleaned_data
            try:
                service.create_registration(
                    actor,
                    request.user,
                    team=form.cleaned_team,
                    association=form.cleaned_association,
                    tournament_name=cleaned["tournament_name"],
                    date_from=cleaned["date_from"],
                    date_to=cleaned["date_to"],
                    comment=cleaned["comment"],
                    is_international=cleaned["is_international"],
                    additional_teams=form.cleaned_additional_teams,
                    additional_referees=form.cleaned_additional_referees,
                )
            except service.NotAllowedError:
                raise PermissionDenied(REFUSED_DETAIL)
            except service.AlreadyWithdrawnError:
                raise PermissionDenied(REFUSED_DETAIL)
            except service.InvalidAssociationError:
                form.add_error(
                    "association",
                    _("gamedays.flagfun.error_invalid_association"),
                )
            except service.InvalidRegistrationError:
                form.add_error(None, _("gamedays.flagfun.error_invalid_registration"))
            else:
                messages.success(request, _("gamedays.flagfun.created_message"))
                return redirect(reverse(FLAGFUN_INDEX))
        return _render_form(request, form, is_edit=False, selected_team=selected_team)


class FlagFunEditView(LoginRequiredMixin, View):
    """Edit an active registration the actor submitted or manages.

    Self-service: ownership (``created_by``) or association/platform
    ``flagfun.manage`` is checked per registration in ``can_edit_registration``
    before rendering or writing; team and association stay immutable.
    """

    self_service = True

    def _check(self, actor, registration):
        if not service.can_edit_registration(actor, registration):
            raise PermissionDenied(REFUSED_DETAIL)
        if registration.withdrawn_at is not None:
            raise PermissionDenied(REFUSED_DETAIL)

    def _initial(self, registration):
        return {
            "tournament_name": registration.tournament_name,
            "date_from": registration.date_from,
            "date_to": registration.date_to,
            "comment": registration.comment,
            "is_international": registration.is_international,
        }

    def _team_rows(self, registration):
        return [
            row.team.description if row.team_id else row.name
            for row in registration.additional_teams.all()
        ]

    def _referee_rows(self, registration):
        return [
            {
                "official_id": (
                    str(row.official_id) if row.official_id is not None else ""
                ),
                "name": "" if row.official_id is not None else row.name,
            }
            for row in registration.additional_referees.all()
        ]

    def get(self, request, pk):
        actor, _unused = actor_for(request)
        registration = _load_registration(pk)
        self._check(actor, registration)
        options, names = _official_options_for(registration)
        form = FlagFunEditForm(
            initial=self._initial(registration),
            official_options=options,
            official_names=names,
            additional_team_rows=self._team_rows(registration),
            additional_referee_rows=self._referee_rows(registration),
        )
        return _render_form(
            request,
            form,
            is_edit=True,
            registration=registration,
            selected_team=registration.team,
        )

    def post(self, request, pk):
        actor, _unused = actor_for(request)
        registration = _load_registration(pk)
        self._check(actor, registration)
        options, names = _official_options_for(registration)
        form = FlagFunEditForm(
            request.POST,
            official_options=options,
            official_names=names,
        )
        if form.is_valid():
            cleaned = form.cleaned_data
            try:
                service.update_registration(
                    actor,
                    request.user,
                    registration,
                    tournament_name=cleaned["tournament_name"],
                    date_from=cleaned["date_from"],
                    date_to=cleaned["date_to"],
                    comment=cleaned["comment"],
                    is_international=cleaned["is_international"],
                    additional_teams=(
                        form.cleaned_additional_teams
                        if form.has_team_rows_field
                        else service.UNSET
                    ),
                    additional_referees=(
                        form.cleaned_additional_referees
                        if form.has_referee_rows_field
                        else service.UNSET
                    ),
                )
            except service.NotAllowedError:
                raise PermissionDenied(REFUSED_DETAIL)
            except service.AlreadyWithdrawnError:
                raise PermissionDenied(REFUSED_DETAIL)
            except service.InvalidAssociationError:
                form.add_error(
                    "association",
                    _("gamedays.flagfun.error_invalid_association"),
                )
            except service.InvalidRegistrationError:
                form.add_error(None, _("gamedays.flagfun.error_invalid_registration"))
            else:
                messages.success(request, _("gamedays.flagfun.updated_message"))
                return redirect(reverse(FLAGFUN_INDEX))
        return _render_form(
            request,
            form,
            is_edit=True,
            registration=registration,
            selected_team=registration.team,
        )


@require_POST
@login_required
def flagfun_withdraw(request, pk):
    """Soft-withdraw an active registration (POST only).

    Self-service: the submitter or an association/platform manager is checked
    per registration through ``can_withdraw_registration`` before the service
    records the withdrawal; ``next`` is only followed when it is a safe URL.
    """
    actor, _unused = actor_for(request)
    registration = get_object_or_404(
        FlagFunRegistration.objects.select_related("team", "association", "created_by"),
        pk=pk,
    )
    if not service.can_withdraw_registration(actor, registration):
        raise PermissionDenied(REFUSED_DETAIL)
    try:
        service.withdraw_registration(actor, request.user, registration)
    except service.NotAllowedError:
        raise PermissionDenied(REFUSED_DETAIL)
    except service.AlreadyWithdrawnError:
        messages.error(request, _("gamedays.flagfun.already_withdrawn"))
    else:
        messages.success(request, _("gamedays.flagfun.withdrawn_message"))
    next_url = request.POST.get("next") or request.GET.get("next")
    if next_url and url_has_allowed_host_and_scheme(
        next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return redirect(next_url)
    return redirect(reverse(FLAGFUN_INDEX))


flagfun_withdraw.self_service = True


class FlagFunAssociationView(CanRequiredMixin, LoginRequiredMixin, View):
    """The association manager's overview of active registrations.

    Decided on ``flagfun.manage`` against the association object: a missing
    association is a 404, an unauthorised actor a 403 and the listing only
    ever reads that association's active registrations.
    """

    can_action = "flagfun.manage"
    template_name = ASSOCIATION_TEMPLATE

    def get_can_object(self):
        if not hasattr(self, "_association"):
            self._association = get_object_or_404(Association, pk=self.kwargs["pk"])
        return self._association

    def get(self, request, pk):
        association = self.get_can_object()
        actor, _unused = actor_for(request)
        entries = [
            {
                "registration": registration,
                "can_edit": service.can_edit_registration(actor, registration),
                "can_withdraw": service.can_withdraw_registration(actor, registration),
            }
            for registration in service.active_registrations_for_association(
                association
            )
        ]
        return render(
            request,
            self.template_name,
            {"association": association, "entries": entries},
        )


@require_GET
@login_required
def flagfun_autocomplete_teams(request):
    """JSON team search for the additional-team inputs (signed-in only).

    Self-service: returns public (non-dummy) teams matching ``q`` so the
    signed-in actor's own registration form can suggest known teams; it
    changes no state and exposes only public team labels.
    """
    actor, _unused = actor_for(request)
    query = (request.GET.get("q") or request.GET.get("term") or "").strip()
    if not query:
        return JsonResponse({"results": []})
    teams = list(
        service.manageable_teams(actor)
        .filter(
            Q(name__icontains=query)
            | Q(description__icontains=query)
            | Q(display_name__icontains=query)
        )
        .order_by("description", "pk")[:20]
    )
    return JsonResponse(
        {
            "results": [
                {
                    "id": team.pk,
                    "name": team.name,
                    "description": team.description,
                    "display_name": team.display_name,
                    "label": team.description or team.display_name or team.name,
                    "value": team.description or team.display_name or team.name,
                }
                for team in teams
            ]
        }
    )


flagfun_autocomplete_teams.self_service = True


__all__ = [
    "FlagFunAssociationView",
    "FlagFunCreateView",
    "FlagFunEditView",
    "FlagFunIndexView",
    "flagfun_autocomplete_teams",
    "flagfun_withdraw",
]
