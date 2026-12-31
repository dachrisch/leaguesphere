import json
from types import SimpleNamespace

import pandas as pd
from django import forms
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy as _lazy
from django.views import View

from core.authz import decide
from core.authz.errors import REFUSED_DETAIL
from core.authz.views import CanRequiredMixin, actor_for
from gamedays.service.club_history_service import ClubHistoryService
from gamedays.service.fan_display_service import update_team_display_name
from gamedays.service.venue import VENUE_ADDRESS_FIELDS, venue_geocode_query
from gamedays.service.venue_geocoding import geocode_address
from gamedays.validators import validate_club_homepage
from roster.service.club_roster_metrics import team_leagues, team_seasons

import gamedays.models

# Create your views here.


CLUB_FORM_FIELDS = (
    "name",
    "display_name",
    "homepage",
    "email",
    "facebook",
    "instagram",
    "youtube",
    "street",
    "postal_code",
    "city",
    "country",
    "venue_name",
    "venue_street",
    "venue_postal_code",
    "venue_city",
    "venue_country",
    "venue_latitude",
    "venue_longitude",
    "venue_coordinate_override",
    "association",
    "logo",
)
_CLUB_FIELD_LABELS = {
    "name": _lazy("teammanager.club_history.field_name"),
    "display_name": _lazy("teammanager.club_history.field_display_name"),
    "logo": _lazy("teammanager.club_history.field_logo"),
    "homepage": _lazy("teammanager.club_history.field_homepage"),
    "email": _lazy("teammanager.club_history.field_email"),
    "facebook": _lazy("teammanager.club_history.field_facebook"),
    "instagram": _lazy("teammanager.club_history.field_instagram"),
    "youtube": _lazy("teammanager.club_history.field_youtube"),
    "street": _lazy("teammanager.club_history.field_street"),
    "postal_code": _lazy("teammanager.club_history.field_postal_code"),
    "city": _lazy("teammanager.club_history.field_city"),
    "country": _lazy("teammanager.club_history.field_country"),
    "venue_name": _lazy("teammanager.club_history.field_venue_name"),
    "venue_street": _lazy("teammanager.club_history.field_venue_street"),
    "venue_postal_code": _lazy("teammanager.club_history.field_venue_postal_code"),
    "venue_city": _lazy("teammanager.club_history.field_venue_city"),
    "venue_country": _lazy("teammanager.club_history.field_venue_country"),
    "venue_latitude": _lazy("teammanager.club_history.field_venue_latitude"),
    "venue_longitude": _lazy("teammanager.club_history.field_venue_longitude"),
    "venue_coordinate_override": _lazy(
        "teammanager.club_history.field_venue_coordinate_override"
    ),
    "association": _lazy("teammanager.club_history.field_association"),
}


class ClubForm(forms.ModelForm):
    """Edit a club profile; the homepage must stay an http/https URL."""

    class Meta:
        model = gamedays.models.Club
        fields = CLUB_FORM_FIELDS
        labels = _CLUB_FIELD_LABELS

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # The map picker replaces the technical help text for this flag.
        self.fields["venue_coordinate_override"].help_text = ""

    def clean_homepage(self):
        value = (self.cleaned_data.get("homepage") or "").strip()
        validate_club_homepage(value)
        return value


def _club_snapshot(club) -> dict:
    values = {}
    for field in CLUB_FORM_FIELDS:
        if field in ("association", "logo"):
            continue
        value = getattr(club, field)
        if field in ("venue_latitude", "venue_longitude"):
            value = None if value is None else str(value)
        values[field] = value
    values["association"] = club.association.name if club.association_id else ""
    values["logo"] = club.logo.name if club.logo else ""
    return values


def _club_changes(before: dict, after: dict) -> dict:
    return {
        field: {"old": before[field], "new": after[field]}
        for field in CLUB_FORM_FIELDS
        if before[field] != after[field]
    }


_TEAM_DISPLAY_FIELD = forms.CharField(max_length=255, required=False, strip=True)


def _team_display_input_name(team) -> str:
    return f"team_{team.pk}_display_name"


def _own_teams(club):
    return list(club.teams.order_by("description", "pk"))


def _sg_teams(club):
    return list(
        gamedays.models.Team.objects.filter(is_sg=True, sg_clubs=club)
        .distinct()
        .order_by("description", "pk")
    )


def _editable_teams(club):
    """Own teams plus SG teams this club participates in (#3267)."""
    own = _own_teams(club)
    own_ids = {team.pk for team in own}
    teams = own + [team for team in _sg_teams(club) if team.pk not in own_ids]
    return sorted(
        teams, key=lambda team: ((team.description or "").casefold(), team.pk or 0)
    )


def _club_team_entries(teams, data=None):
    """The club's editable teams with their validated display-name state.

    Own teams (``Team.club == club``) and SG teams this club participates in
    are editable by the club manager; foreign team ids in POST are ignored
    because they are never looked up.
    """
    team_ids = [team.pk for team in teams]
    season_by_team, _club_season_id = team_seasons(team_ids)
    leagues_by_team = team_leagues(team_ids, season_by_team)
    entries = []
    for team in teams:
        input_name = _team_display_input_name(team)
        raw = (
            data.get(input_name, team.display_name or "")
            if data is not None
            else (team.display_name or "")
        )
        cleaned = raw
        error = None
        if data is not None:
            try:
                cleaned = _TEAM_DISPLAY_FIELD.clean(raw)
            except forms.ValidationError as exc:
                error = exc
        entries.append(
            {
                "team": team,
                "input_name": input_name,
                "value": raw,
                "cleaned": cleaned if error is None else (team.display_name or ""),
                "error": error,
                "leagues": leagues_by_team.get(team.pk, ()),
            }
        )
    return entries


class ClubEditView(LoginRequiredMixin, CanRequiredMixin, View):
    """Server-rendered club profile edit at ``/club/<slug>/edit/``."""

    template_name = "club_edit.html"
    can_action = "club.manage"

    def get_can_object(self):
        if not hasattr(self, "_club"):
            self._club = gamedays.models.Club.objects.select_related("association").get(
                slug=self.kwargs["slug"]
            )
        return self._club

    def legacy_check(self):
        return bool(self.request.user.is_staff)

    def get_can_league(self, league):
        # a club is not narrowed by the session's active league
        return None

    def _allowed(self, club) -> bool:
        actor, _league = actor_for(self.request)
        return decide(
            actor,
            self.can_action,
            club,
            None,
            legacy=lambda: bool(self.request.user.is_staff),
        )

    def _context(self, club, form, team_entries):
        return {
            "club": club,
            "form": form,
            "team_entries": team_entries,
            "ui_labels": {
                "searching": _("teammanager.club_edit.venue_map_searching"),
                "geocode_failed": _("teammanager.club_edit.venue_map_geocode_failed"),
            },
        }

    def get(self, request, *args, **kwargs):
        club = self.get_can_object()
        team_entries = _club_team_entries(_editable_teams(club))
        return render(
            request,
            self.template_name,
            self._context(club, ClubForm(instance=club), team_entries),
        )

    def post(self, request, *args, **kwargs):
        club = self.get_can_object()
        if not self._allowed(club):  # recheck the write, never trust the form
            raise PermissionDenied(REFUSED_DETAIL)
        before = _club_snapshot(club)
        form = ClubForm(request.POST, request.FILES, instance=club)
        team_entries = _club_team_entries(_editable_teams(club), request.POST)
        team_errors = any(entry["error"] is not None for entry in team_entries)
        if form.is_valid() and not team_errors:
            team_changes = [
                (entry["team"], entry["cleaned"])
                for entry in team_entries
                if entry["cleaned"] != (entry["team"].display_name or "")
            ]
            with transaction.atomic():
                saved = form.save()
                changes = _club_changes(before, _club_snapshot(saved))
                if changes or not team_changes:
                    ClubHistoryService.record(
                        actor=request.user,
                        action="updated",
                        club=saved,
                        changes=changes,
                        note=_("teammanager.club_edit.audit_note"),
                    )
                for team, value in team_changes:
                    update_team_display_name(
                        team,
                        value,
                        actor=request.user,
                        note=_("teammanager.club_edit.team_audit_note"),
                    )
            messages.success(request, _("teammanager.club_edit.saved"))
            return redirect("club-detail", slug=saved.slug)
        return render(
            request,
            self.template_name,
            self._context(club, form, team_entries),
        )


class ClubVenueGeocodeView(LoginRequiredMixin, CanRequiredMixin, View):
    """Resolve a club's venue address to map coordinates for the edit picker.

    Uses the same server-side Nominatim service as ``Club.save()`` (identifying
    User-Agent, rate limit) so the browser never calls Nominatim directly.
    """

    can_action = "club.manage"
    http_method_names = ["get"]

    def get_can_object(self):
        if not hasattr(self, "_club"):
            self._club = gamedays.models.Club.objects.select_related("association").get(
                slug=self.kwargs["slug"]
            )
        return self._club

    def legacy_check(self):
        return bool(self.request.user.is_staff)

    def get_can_league(self, league):
        return None

    def get(self, request, *args, **kwargs):
        venue = SimpleNamespace(
            **{
                field: str(request.GET.get(field) or "").strip()[:255]
                for field in VENUE_ADDRESS_FIELDS
            }
        )
        query = venue_geocode_query(venue)
        if not query:
            return JsonResponse({"found": False}, status=400)
        coordinates = geocode_address(query)
        if coordinates is None:
            return JsonResponse({"found": False})
        latitude, longitude = coordinates
        return JsonResponse(
            {
                "found": True,
                "latitude": str(latitude),
                "longitude": str(longitude),
            }
        )


def showachievements(request):
    if request.user.is_authenticated is False or request.user.is_superuser is False:
        return redirect("login")
    achievements = pd.DataFrame(
        gamedays.models.Achievement.objects.all().values()
    ).to_json(orient="split")
    achievements = json.loads(achievements)
    return render(request, "showAchievements.html", {"achievements": achievements})
