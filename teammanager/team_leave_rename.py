"""Server-rendered team leave-club + rename workflow (#3266).

The views are thin over ``team_leave_rename_service`` and the access kernel:
every GET and POST re-checks the same permission server-side, foreign ids are
rejected instead of trusted, and approval is a Liga-Admin (``team.manage`` at
league scope) decision consistent with the league transfer workflow.
"""

from dal import autocomplete
from django import forms
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy
from django.views import View

from core.authz import decide
from core.authz.errors import REFUSED_DETAIL
from core.authz.views import CanRequiredMixin, actor_for
from gamedays.models import Association, Club, League, Team, TeamLeaveRenameRequest
from gamedays.service.season import current_league_ids
from gamedays.service.team_urls import canonical_club_for_team, team_dashboard_url
from gamedays.service.team_leave_rename_service import (
    CLUB_FIELDS,
    TeamLeaveRenameNotPending,
    approve_team_leave_rename_request,
    create_team_leave_rename_request,
    reject_team_leave_rename_request,
    validate_team_leave_rename,
)

NEW_CLUB_FIELD_NAMES = (
    "new_club_name",
    "new_club_display_name",
    "new_club_homepage",
    "new_club_street",
    "new_club_postal_code",
    "new_club_city",
    "new_club_country",
    "new_club_venue_name",
    "new_club_venue_street",
    "new_club_venue_postal_code",
    "new_club_venue_city",
    "new_club_venue_country",
    "new_club_association",
)


class TeamLeaveRenameForm(forms.Form):
    destination_club = forms.ModelChoiceField(
        queryset=Club.objects.none(),
        required=False,
        label=gettext_lazy("teammanager.team_leave_rename.form_destination_club"),
        widget=autocomplete.ModelSelect2(
            url="/dal/club",
            attrs={
                "data-placeholder": gettext_lazy(
                    "teammanager.team_leave_rename.form_destination_club_placeholder"
                )
            },
        ),
    )
    new_club_name = forms.CharField(
        max_length=255,
        required=False,
        label=gettext_lazy("teammanager.team_leave_rename.form_new_club_name"),
    )
    new_club_display_name = forms.CharField(
        max_length=255,
        required=False,
        label=gettext_lazy("teammanager.team_leave_rename.form_new_club_display_name"),
    )
    new_club_homepage = forms.CharField(
        max_length=500,
        required=False,
        label=gettext_lazy("teammanager.team_leave_rename.form_new_club_homepage"),
    )
    new_club_street = forms.CharField(
        max_length=255,
        required=False,
        label=gettext_lazy("teammanager.team_leave_rename.form_new_club_street"),
    )
    new_club_postal_code = forms.CharField(
        max_length=20,
        required=False,
        label=gettext_lazy("teammanager.team_leave_rename.form_new_club_postal_code"),
    )
    new_club_city = forms.CharField(
        max_length=100,
        required=False,
        label=gettext_lazy("teammanager.team_leave_rename.form_new_club_city"),
    )
    new_club_country = forms.CharField(
        max_length=100,
        required=False,
        label=gettext_lazy("teammanager.team_leave_rename.form_new_club_country"),
    )
    new_club_venue_name = forms.CharField(
        max_length=255,
        required=False,
        label=gettext_lazy("teammanager.team_leave_rename.form_new_club_venue_name"),
    )
    new_club_venue_street = forms.CharField(
        max_length=255,
        required=False,
        label=gettext_lazy("teammanager.team_leave_rename.form_new_club_venue_street"),
    )
    new_club_venue_postal_code = forms.CharField(
        max_length=20,
        required=False,
        label=gettext_lazy(
            "teammanager.team_leave_rename.form_new_club_venue_postal_code"
        ),
    )
    new_club_venue_city = forms.CharField(
        max_length=100,
        required=False,
        label=gettext_lazy("teammanager.team_leave_rename.form_new_club_venue_city"),
    )
    new_club_venue_country = forms.CharField(
        max_length=100,
        required=False,
        label=gettext_lazy("teammanager.team_leave_rename.form_new_club_venue_country"),
    )
    new_club_association = forms.ModelChoiceField(
        queryset=Association.objects.none(),
        required=False,
        label=gettext_lazy("teammanager.team_leave_rename.form_new_club_association"),
    )
    new_name = forms.CharField(
        max_length=100,
        label=gettext_lazy("teammanager.team_leave_rename.form_new_name"),
    )
    new_description = forms.CharField(
        max_length=255,
        label=gettext_lazy("teammanager.team_leave_rename.form_new_description"),
    )
    new_display_name = forms.CharField(
        max_length=255,
        required=False,
        label=gettext_lazy("teammanager.team_leave_rename.form_new_display_name"),
    )
    reason = forms.CharField(
        widget=forms.Textarea(attrs={"rows": 3}),
        label=gettext_lazy("teammanager.team_leave_rename.form_reason"),
    )
    effective_date = forms.DateField(
        initial=timezone.localdate,
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        input_formats=["%Y-%m-%d"],
        label=gettext_lazy("teammanager.team_leave_rename.form_effective_date"),
    )

    def __init__(self, *args, team, **kwargs):
        self.team = team
        super().__init__(*args, **kwargs)
        self.fields["destination_club"].queryset = Club.objects.order_by("name")
        self.fields["new_club_association"].queryset = Association.objects.order_by(
            "name"
        )
        self.fields["new_name"].initial = team.name
        self.fields["new_description"].initial = team.description
        self.fields["new_display_name"].initial = team.display_name or ""

    def new_club_data(self):
        cleaned = self.cleaned_data
        if not any(
            cleaned.get(name) not in ("", None) for name in NEW_CLUB_FIELD_NAMES
        ):
            return {}
        association = cleaned.get("new_club_association")
        return {
            "name": cleaned.get("new_club_name", ""),
            "display_name": cleaned.get("new_club_display_name", ""),
            "homepage": cleaned.get("new_club_homepage", ""),
            "street": cleaned.get("new_club_street", ""),
            "postal_code": cleaned.get("new_club_postal_code", ""),
            "city": cleaned.get("new_club_city", ""),
            "country": cleaned.get("new_club_country", ""),
            "venue_name": cleaned.get("new_club_venue_name", ""),
            "venue_street": cleaned.get("new_club_venue_street", ""),
            "venue_postal_code": cleaned.get("new_club_venue_postal_code", ""),
            "venue_city": cleaned.get("new_club_venue_city", ""),
            "venue_country": cleaned.get("new_club_venue_country", ""),
            "association": association.pk if association is not None else None,
        }

    def clean(self):
        cleaned = super().clean()
        if (
            not self.team.is_sg
            and not cleaned.get("destination_club")
            and not self.new_club_data()
        ):
            self.add_error(
                "destination_club",
                _("teammanager.team_leave_rename.club_required"),
            )
        if cleaned.get("effective_date") is None:
            return cleaned
        try:
            validate_team_leave_rename(
                self.team,
                destination_club=cleaned.get("destination_club"),
                new_club_data=self.new_club_data(),
                new_name=cleaned.get("new_name"),
                new_description=cleaned.get("new_description"),
                new_display_name=cleaned.get("new_display_name"),
                reason=cleaned.get("reason"),
                effective_date=cleaned.get("effective_date"),
            )
        except ValidationError as error:
            self.add_error(None, error)
        return cleaned

    def service_kwargs(self):
        cleaned = self.cleaned_data
        return {
            "destination_club": cleaned.get("destination_club"),
            "new_club_data": self.new_club_data(),
            "new_name": cleaned.get("new_name"),
            "new_description": cleaned.get("new_description"),
            "new_display_name": cleaned.get("new_display_name"),
            "reason": cleaned.get("reason"),
            "effective_date": cleaned.get("effective_date"),
        }


def _legacy(request):
    return lambda: bool(getattr(request.user, "is_staff", False))


def _team_url(team) -> str:
    club = canonical_club_for_team(team)
    if club is None:
        return reverse("teammanager")
    return team_dashboard_url(team, None, club=club) or reverse("teammanager")


class TeamLeaveRenameAccessMixin(CanRequiredMixin):
    """Declares the workflow's kernel action for the view guard.

    Request creation may also be authorized by ``club.manage`` on the source
    club, so every view applies the combined rule server-side for its own
    object; this mixin only supplies the declared action.
    """

    can_action = "team.manage"

    def dispatch(self, request, *args, **kwargs):
        return super(CanRequiredMixin, self).dispatch(request, *args, **kwargs)


def can_request_team_leave_rename(request, team) -> bool:
    """May the request's user propose a change for this team?"""
    user = getattr(request, "user", None)
    if user is None or not getattr(user, "is_authenticated", False):
        return False
    actor, _league = actor_for(request)
    legacy = _legacy(request)
    if team.is_sg:
        for club in team.sg_clubs.all():
            if decide(actor, "club.manage", club, None, legacy=legacy):
                return True
    elif team.club_id and decide(actor, "club.manage", team.club, None, legacy=legacy):
        return True
    league_ids = current_league_ids(team)
    for league_id in league_ids:
        if decide(actor, "team.manage", League(pk=league_id), None, legacy=legacy):
            return True
    if not league_ids:
        return bool(decide(actor, "team.manage", None, None, legacy=legacy))
    return False


def can_decide_team_leave_rename(request, team) -> bool:
    """Only a Liga-Admin (``team.manage`` at league scope) decides."""
    user = getattr(request, "user", None)
    if user is None or not getattr(user, "is_authenticated", False):
        return False
    actor, _league = actor_for(request)
    legacy = _legacy(request)
    league_ids = current_league_ids(team)
    if not league_ids:
        return bool(decide(actor, "team.manage", None, None, legacy=legacy))
    return any(
        decide(actor, "team.manage", League(pk=league_id), None, legacy=legacy)
        for league_id in league_ids
    )


def can_view_team_leave_rename(request, request_obj) -> bool:
    return can_decide_team_leave_rename(request, request_obj.team) or (
        can_request_team_leave_rename(request, request_obj.team)
    )


class TeamLeaveRenameCreateView(LoginRequiredMixin, TeamLeaveRenameAccessMixin, View):
    template_name = "team_leave_rename_form.html"

    def _team(self):
        return get_object_or_404(
            Team.objects.select_related("club").prefetch_related("sg_clubs"),
            pk=self.kwargs["team_id"],
        )

    def _context(self, team, form):
        return {
            "team": team,
            "form": form,
            "is_sg": team.is_sg,
            "can_decide": can_decide_team_leave_rename(self.request, team),
            "cancel_url": _team_url(team),
        }

    def get(self, request, *args, **kwargs):
        team = self._team()
        if not can_request_team_leave_rename(request, team):
            raise PermissionDenied(REFUSED_DETAIL)
        return render(
            request,
            self.template_name,
            self._context(team, TeamLeaveRenameForm(team=team)),
        )

    def post(self, request, *args, **kwargs):
        team = self._team()
        if not can_request_team_leave_rename(request, team):
            raise PermissionDenied(REFUSED_DETAIL)
        form = TeamLeaveRenameForm(request.POST, team=team)
        if form.is_valid():
            try:
                created = create_team_leave_rename_request(
                    team, request.user, **form.service_kwargs()
                )
            except ValidationError as error:
                form.add_error(None, error)
            else:
                messages.success(
                    request, _("teammanager.team_leave_rename.request_created")
                )
                return redirect("team-leave-rename-detail", pk=created.pk)
        return render(request, self.template_name, self._context(team, form))


class TeamLeaveRenameDetailView(LoginRequiredMixin, TeamLeaveRenameAccessMixin, View):
    template_name = "team_leave_rename_detail.html"

    def _request_obj(self):
        return get_object_or_404(
            TeamLeaveRenameRequest.objects.select_related(
                "team__club",
                "source_club",
                "destination_club",
                "requested_by",
                "decided_by",
            ).prefetch_related("team__name_history", "team__sg_clubs"),
            pk=self.kwargs["pk"],
        )

    def _context(self, leave_request, error=None):
        return {
            "leave_request": leave_request,
            "can_decide": can_decide_team_leave_rename(
                self.request, leave_request.team
            ),
            "team_url": _team_url(leave_request.team),
            "moodle_results": leave_request.moodle_sync_results or [],
            "error": error,
        }

    def get(self, request, *args, **kwargs):
        leave_request = self._request_obj()
        if not can_view_team_leave_rename(request, leave_request):
            raise PermissionDenied(REFUSED_DETAIL)
        return render(request, self.template_name, self._context(leave_request))

    def post(self, request, *args, **kwargs):
        leave_request = self._request_obj()
        if not can_decide_team_leave_rename(request, leave_request.team):
            raise PermissionDenied(REFUSED_DETAIL)
        action = request.POST.get("action")
        note = request.POST.get("note", "")
        if action not in ("approve", "reject"):
            return HttpResponseBadRequest("invalid action")
        try:
            if action == "approve":
                approve_team_leave_rename_request(
                    leave_request, request.user, note=note
                )
            else:
                reject_team_leave_rename_request(leave_request, request.user, note=note)
        except TeamLeaveRenameNotPending as error:
            return render(
                request,
                self.template_name,
                self._context(self._request_obj(), error=error.messages[0]),
                status=400,
            )
        except ValidationError as error:
            return render(
                request,
                self.template_name,
                self._context(leave_request, error="; ".join(error.messages)),
                status=400,
            )
        leave_request = self._request_obj()
        if action == "approve":
            results = leave_request.moodle_sync_results or []
            if any(
                row.get("status") in ("unlinked", "failed", "disabled")
                for row in results
            ):
                messages.warning(
                    request, _("teammanager.team_leave_rename.approved_with_warnings")
                )
            else:
                messages.success(request, _("teammanager.team_leave_rename.approved"))
        else:
            messages.success(request, _("teammanager.team_leave_rename.rejected"))
        return redirect("team-leave-rename-detail", pk=leave_request.pk)


class TeamLeaveRenameListView(LoginRequiredMixin, TeamLeaveRenameAccessMixin, View):
    template_name = "team_leave_rename_list.html"

    def get(self, request, *args, **kwargs):
        status_filter = kwargs.get("status") or request.GET.get("status", "pending")
        if status_filter not in ("pending", "approved", "rejected", "all"):
            status_filter = "pending"
        queryset = TeamLeaveRenameRequest.objects.select_related(
            "team__club",
            "source_club",
            "destination_club",
            "requested_by",
            "decided_by",
        ).order_by("-requested_at", "-pk")
        if status_filter != "all":
            queryset = queryset.filter(status=status_filter)
        rows = [row for row in queryset if can_view_team_leave_rename(request, row)]
        return render(
            request,
            self.template_name,
            {
                "requests": rows,
                "status": status_filter,
                "status_tabs": ("pending", "approved", "rejected", "all"),
            },
        )
