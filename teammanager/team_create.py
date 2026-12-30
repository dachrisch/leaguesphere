"""League-manager flow for creating a new team belonging to a club."""

from django import forms
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy
from django.views import View

from core.authz import decide
from core.authz.errors import REFUSED_DETAIL
from core.authz.views import CanRequiredMixin, actor_for
from gamedays.models import Association, Club, League
from gamedays.service.team_leave_rename_service import create_team_for_club
from gamedays.service.team_urls import team_dashboard_url
from teammanager.team_leave_rename import TeamLeaveRenameForm


class TeamCreateForm(TeamLeaveRenameForm):
    """The leave-rename form without reason/date, plus the target league."""

    league = forms.ModelChoiceField(
        queryset=League.objects.none(),
        label=gettext_lazy("teammanager.team_create.form_league"),
    )

    def __init__(self, *args, leagues=None, **kwargs):
        super(TeamLeaveRenameForm, self).__init__(*args, **kwargs)
        self.fields.pop("reason", None)
        self.fields.pop("effective_date", None)
        self.fields["destination_club"].queryset = Club.objects.order_by("name")
        self.fields["new_club_association"].queryset = Association.objects.order_by(
            "name"
        )
        if leagues is not None:
            self.fields["league"].queryset = leagues

    def clean(self):
        cleaned = super(TeamLeaveRenameForm, self).clean()
        if not cleaned.get("destination_club") and not self.new_club_data():
            self.add_error(
                "destination_club",
                _("teammanager.team_leave_rename.club_required"),
            )
        return cleaned

    def service_kwargs(self):
        cleaned = self.cleaned_data
        return {
            "league": cleaned.get("league"),
            "destination_club": cleaned.get("destination_club"),
            "new_club_data": self.new_club_data(),
            "new_name": cleaned.get("new_name"),
            "new_description": cleaned.get("new_description"),
            "new_display_name": cleaned.get("new_display_name") or "",
        }


def _legacy(request):
    return bool(getattr(request.user, "is_staff", False))


def manageable_leagues(request):
    """Leagues whose league manager (``team.manage``) may create a team."""
    user = getattr(request, "user", None)
    if user is None or not getattr(user, "is_authenticated", False):
        return League.objects.none()
    actor, _active = actor_for(request)
    legacy = lambda: _legacy(request)
    leagues = [
        league
        for league in League.objects.order_by("name")
        if decide(actor, "team.manage", None, league, legacy=legacy)
    ]
    return League.objects.filter(pk__in=[league.pk for league in leagues]).order_by(
        "name"
    )


class TeamCreateView(LoginRequiredMixin, CanRequiredMixin, View):
    template_name = "team_leave_rename_form.html"
    can_action = "team.manage"

    def legacy_check(self):
        return _legacy(self.request)

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        if not manageable_leagues(request).exists():
            raise PermissionDenied(REFUSED_DETAIL)
        return View.dispatch(self, request, *args, **kwargs)

    def _context(self, form):
        return {
            "team": None,
            "form": form,
            "is_sg": False,
            "is_create": True,
            "can_decide": False,
            "cancel_url": reverse("teammanager"),
        }

    def get(self, request, *args, **kwargs):
        leagues = manageable_leagues(request)
        return render(
            request,
            self.template_name,
            self._context(TeamCreateForm(leagues=leagues)),
        )

    def post(self, request, *args, **kwargs):
        leagues = manageable_leagues(request)
        form = TeamCreateForm(request.POST, leagues=leagues)
        if form.is_valid():
            try:
                team = create_team_for_club(request.user, **form.service_kwargs())
            except ValidationError as error:
                form.add_error(None, error)
            else:
                messages.success(request, _("teammanager.team_create.created"))
                return redirect(team_dashboard_url(team, None, club=team.club))
        return render(request, self.template_name, self._context(form))
