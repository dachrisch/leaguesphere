"""The team edit page at ``/club/<slug>/team/<pk>/edit/``.

Only the logo, display name, association, club and category are editable; the
remaining team fields are shown read-only.  The view is decided on
``roster.edit`` on the team (the old ``editteam`` rule).
"""

from django import forms
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy
from django.views import View

from core.authz import decide
from core.authz.errors import REFUSED_DETAIL
from core.authz.views import CanRequiredMixin, actor_for
from gamedays.models import Association, Club, Team, UserProfile
from gamedays.service.club_visibility import (
    exclude_dummy_teams,
    public_clubs,
)
from gamedays.service.sg_service import team_belongs_to_club
from gamedays.service.team_urls import canonical_club_for_team, team_dashboard_url


class TeamEditForm(forms.ModelForm):
    class Meta:
        model = Team
        fields = ("logo", "display_name", "association", "club", "category")
        labels = {
            "logo": gettext_lazy("teammanager.club_history.field_logo"),
            "display_name": gettext_lazy("teammanager.club_history.field_display_name"),
            "association": gettext_lazy("teammanager.club_history.field_association"),
            "club": gettext_lazy("teammanager.team_edit.form_club"),
            "category": gettext_lazy("teammanager.club_history.field_category"),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["association"].queryset = Association.objects.order_by("name")
        self.fields["association"].required = False
        self.fields["club"].queryset = public_clubs(Club.objects.all()).order_by("name")
        is_sg = bool(self.instance.pk and self.instance.is_sg)
        self.fields["club"].required = not is_sg
        if is_sg:
            self.fields["club"].disabled = True


def _legacy_manages_team(user, team) -> bool:
    if not getattr(user, "is_authenticated", False):
        return False
    if getattr(user, "is_superuser", False):
        return True
    profile = UserProfile.objects.filter(user=user, team=team).first()
    return bool(profile and profile.check_teammanager())


class TeamEditView(LoginRequiredMixin, CanRequiredMixin, View):
    template_name = "team_edit.html"
    can_action = "roster.edit"

    def get_can_object(self):
        if not hasattr(self, "_team"):
            team = get_object_or_404(
                exclude_dummy_teams(
                    Team.objects.select_related("club", "association")
                ).prefetch_related("sg_clubs", "name_history"),
                pk=self.kwargs["pk"],
            )
            club = get_object_or_404(
                public_clubs(Club.objects.all()), slug=self.kwargs["slug"]
            )
            if not team_belongs_to_club(team, club):
                raise Http404("team not found")
            self._team = team
        return self._team

    def get_can_league(self, league):
        return None

    def legacy_check(self):
        return _legacy_manages_team(self.request.user, self._team)

    def _allowed(self, team) -> bool:
        actor, _unused = actor_for(self.request)
        return decide(
            actor,
            self.can_action,
            team,
            None,
            legacy=lambda: _legacy_manages_team(self.request.user, team),
        )

    def _cancel_url(self, team) -> str:
        club = canonical_club_for_team(team)
        if club is None:
            return reverse("teammanager")
        return team_dashboard_url(team, None, club=club)

    def _context(self, team, form):
        return {
            "team": team,
            "form": form,
            "cancel_url": self._cancel_url(team),
        }

    def get(self, request, *args, **kwargs):
        team = self.get_can_object()
        return render(
            request,
            self.template_name,
            self._context(team, TeamEditForm(instance=team)),
        )

    def post(self, request, *args, **kwargs):
        team = self.get_can_object()
        if not self._allowed(team):  # recheck the write
            raise PermissionDenied(REFUSED_DETAIL)
        form = TeamEditForm(request.POST, request.FILES, instance=team)
        if form.is_valid():
            form.save()
            messages.success(request, _("teammanager.team_edit.saved"))
            return redirect(self._cancel_url(team))
        return render(request, self.template_name, self._context(team, form))
