import json
from types import SimpleNamespace

import pandas as pd
from django import forms
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import ProtectedError
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, render, redirect
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy as _lazy
from django.views import View
from django.views.decorators.http import require_http_methods, require_POST

from core.authz import OFF, ON, SHADOW, can, decide, shadow_compare
from core.authz.errors import REFUSED_DETAIL
from core.authz.views import CanRequiredMixin, actor_for, can_required, refusal
from gamedays.service.club_history_service import ClubHistoryService
from gamedays.service.fan_display_service import update_team_display_name
from gamedays.service.roster_visibility import visible_team_ids
from gamedays.service.venue import VENUE_ADDRESS_FIELDS, venue_geocode_query
from gamedays.service.venue_geocoding import geocode_address
from gamedays.validators import validate_club_homepage
from passcheck.api.authz import VISIBILITY_ACTION, visibility_mode
from roster.service.club_roster_metrics import team_leagues, team_seasons
from teammanager.player_csv import PlayerCsvError, import_players
from teammanager.team_leave_rename import can_request_team_leave_rename

import gamedays.models

# Create your views here.


class Teamform(forms.ModelForm):
    class Meta:
        model = gamedays.models.Team
        # SG membership (is_sg/sg_clubs) is configured through the league
        # admin/domain service, never by the team edit form.
        fields = [
            "name",
            "description",
            "location",
            "logo",
            "association",
            "club",
            "category",
        ]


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


class Userform(forms.ModelForm):
    class Meta:
        model = gamedays.models.UserProfile
        exclude = ["team", "user"]


def createteam(request):
    if request.user.is_superuser:
        if request.method == "POST":
            form = Teamform(request.POST, request.FILES)
            if form.is_valid():
                new_Team = form.save()
                return redirect(showteams)
            else:
                form = Teamform()
        else:
            form = Teamform()
        return render(request, "createTeam.html", {"form": form})
    else:
        return redirect("login")


def _visible_team(actor, team) -> bool:
    """Is ``team`` in the actor's visible roster set? (R5-2, D12)"""
    ids = visible_team_ids(actor)
    return ids is None or team.pk in ids


def _gate_visible_team(request, team):
    """Hide a team the actor may not see while ``visibility`` is *on* (R5-2).

    A detail page for a team outside the actor's rosters answers 404, not 403
    (R49): the object is invisible, and an error must not reveal it. *Off*
    keeps today's page; *shadow* keeps it and records the comparison (D33).
    A player without a team has nothing to hide.
    """
    if team is None:
        return
    actor, league = actor_for(request)
    mode = visibility_mode(actor, team, league)
    if mode == OFF:
        return
    visible = _visible_team(actor, team)
    if mode == ON and not visible:
        raise Http404("team not found")
    if mode == SHADOW:
        shadow_compare(actor, VISIBILITY_ACTION, team, league, True, visible)


def showteams(request):
    from gamedays.service.club_visibility import public_teams

    all_teams = public_teams(
        gamedays.models.Team.objects.prefetch_related("name_history")
    )
    # R5-2: with the ``visibility`` area *on* for the request's league, the
    # team list is the actor's visible set; *off* is today's full list.
    actor, league = actor_for(request)
    if league is not None:
        mode = visibility_mode(actor, None, league)
        if mode != OFF:
            ids = visible_team_ids(actor)
            if mode == ON and ids is not None:
                all_teams = all_teams.filter(pk__in=ids)
            elif mode == SHADOW:
                # today's full list, and one comparison per row for the R43
                # evidence (no query of its own: ``None`` + league names it)
                for team in all_teams:
                    shadow_compare(
                        actor,
                        VISIBILITY_ACTION,
                        None,
                        league,
                        True,
                        ids is None or team.pk in ids,
                    )
    return render(request, "showTeams.html", {"teams": all_teams})


def teamdetail(request, team_id):
    members = []

    team = get_object_or_404(
        gamedays.models.Team.objects.select_related("club").prefetch_related(
            "name_history"
        ),
        pk=team_id,
    )
    _gate_visible_team(request, team)
    members = list(gamedays.models.UserProfile.objects.filter(team=team))
    actor, league = actor_for(request)
    allow_button_view = decide(
        actor,
        "roster.edit",
        team,
        league,
        legacy=lambda: _manages_team(request, team),
    )
    for member in members:
        member.permissions = member.get_permisions()
    # R6-7 (D44): a hidden action offers its request instead, while the people
    # area is on; with the area off this is None and the page is as today. No
    # offer to someone who holds the right and only sees the legacy answer
    # (the rosters area off): they get today's page.
    request_access = None
    if not allow_button_view:
        request_access = refusal(actor, "roster.edit", team, league)
        if request_access is not None and can(actor, "roster.edit", team, league):
            request_access = None
    return render(
        request,
        "Teamdetail.html",
        {
            "team": team,
            "members": members,
            "allow_button_view": allow_button_view,
            "request_access": request_access,
            "can_leave_rename": can_request_team_leave_rename(request, team),
        },
    )


@require_POST
def deleteteam(request, team_id):
    """Delete a team without games (POST only: a followed link must not)."""
    if not request.user.is_superuser:
        return redirect("login")
    team = _team(team_id)
    try:
        team.delete()
    except ProtectedError:
        messages.error(request, _("teammanager.team_detail.delete_team_in_use"))
        return redirect(teamdetail, team_id=team_id)
    return redirect(showteams)


@can_required(
    "roster.edit",
    legacy=lambda request, team_id: _manages_team_id(request, team_id),
    get_object=lambda request, team_id: _team(team_id),
    refused=lambda request, team_id: redirect("login"),
)
def createuser(request, team_id):
    """Add a player profile to a team: ``roster.edit`` on the team (R3-5)."""
    if request.method == "POST":
        form = Userform(request.POST, request.FILES)
        if form.is_valid():
            obj = form.save(commit=False)
            obj.team = _team(team_id)
            obj.save()
            return redirect(teamdetail, team_id=team_id)
        else:
            form = Userform()
    else:
        form = Userform()
    return render(request, "createUser.html", {"form": form})


@can_required(
    "roster.edit",
    legacy=lambda request, team_id: _manages_team_pk(request, team_id),
    get_object=lambda request, team_id: _team(team_id),
    refused=lambda request, team_id: redirect("login"),
)
def editteam(request, team_id):
    """Edit a team's details: ``roster.edit`` on the team (R3-5).

    No catalogue action covers a team's own details; today its team manager
    edits them, which ``roster.edit`` keeps.
    """
    team = _team(team_id)
    if request.method == "POST":
        form = Teamform(request.POST, request.FILES, instance=team)
        if form.is_valid():
            form.save()
            return redirect(showteams)
        else:
            form = Teamform(instance=team)
    else:
        form = Teamform(instance=team)
    return render(request, "editTeam.html", {"form": form, "team": team})


@require_http_methods(["GET", "POST"])
@can_required(
    "roster.edit",
    legacy=lambda request, user_id: _manages_profile(request, user_id),
    get_object=lambda request, user_id: _profile_team(user_id),
    refused=lambda request, user_id: redirect("login"),
)
def edituser(request, user_id):
    """Edit a player profile: ``roster.edit`` on its team (R3-5).

    GET renders the form; only POST writes.
    """
    user_is_being_edited = get_object_or_404(gamedays.models.UserProfile, pk=user_id)
    if request.method == "POST":
        form = Userform(request.POST, instance=user_is_being_edited)
        if form.is_valid():
            form.save()
            return redirect(teamdetail, team_id=user_is_being_edited.team_id)
        else:
            form = Userform(instance=user_is_being_edited)
    else:
        form = Userform(instance=user_is_being_edited)
    return render(
        request, "editUser.html", {"form": form, "user": user_is_being_edited}
    )


@require_POST
@can_required(
    "roster.edit",
    legacy=lambda request, user_id: _manages_profile(request, user_id),
    get_object=lambda request, user_id: _profile_team(user_id),
    refused=lambda request, user_id: _refuse_delete(request, user_id),
)
def deleteuser(request, user_id):
    """Delete a player profile: ``roster.edit`` on its team (R3-5). POST only
    (a GET deleted before: the declared equivalence diff)."""
    user_is_being_deleted = get_object_or_404(gamedays.models.UserProfile, pk=user_id)
    user_is_being_deleted.delete()
    return redirect(teamdetail, team_id=user_is_being_deleted.team_id)


# --- today's checks: the legacy answers of the decisions above (R3-5) --------


def _team(team_id):
    return get_object_or_404(gamedays.models.Team, pk=team_id)


def _own_profile(request):
    """The account's profile; ``None`` for the many accounts without one."""
    return gamedays.models.UserProfile.objects.filter(user=request.user).first()


def _profile_team(user_id):
    profile = gamedays.models.UserProfile.objects.select_related("team")
    return get_object_or_404(profile, pk=user_id).team


def _manages_team(request, team) -> bool:
    """Today's rule: the superuser, or a team manager profile of that team."""
    if not request.user.is_authenticated:
        return False
    if request.user.is_superuser:
        return True
    profile = _own_profile(request)
    return bool(profile and team == profile.team and profile.check_teammanager())


def _manages_team_pk(request, team_id) -> bool:
    """Today's ``editteam`` rule: the team loads before the superuser test."""
    if not request.user.is_authenticated:
        return False
    return _manages_team(request, _team(team_id))


def _manages_team_id(request, team_id) -> bool:
    """Today's ``createuser`` rule (compares the team id)."""
    if not request.user.is_authenticated:
        return False
    if request.user.is_superuser:
        return True
    profile = _own_profile(request)
    return bool(profile and profile.team_id == team_id and profile.check_teammanager())


def _manages_profile(request, user_id) -> bool:
    """Today's ``edituser``/``deleteuser`` rule: a team manager of the profile's team."""
    if not request.user.is_authenticated:
        return False
    if request.user.is_superuser:
        return True
    editor = _own_profile(request)
    edited = get_object_or_404(gamedays.models.UserProfile, pk=user_id)
    return bool(
        editor and editor.team_id == edited.team_id and editor.check_teammanager()
    )


def _refuse_delete(request, user_id):
    """Today's refusal: the anonymous to the login, anyone else back to the team."""
    if not request.user.is_authenticated:
        return redirect("login")
    profile = get_object_or_404(gamedays.models.UserProfile, pk=user_id)
    return redirect(teamdetail, team_id=profile.team_id)


def playerdetail(request, player_id):
    achievements = {}
    # `gamedays` is the module here: a local of the same name shadowed it and
    # made this view a 500 on every call (found while gating it for R5-2).
    player = get_object_or_404(
        gamedays.models.UserProfile.objects.select_related("team"), pk=player_id
    )
    _gate_visible_team(request, player.team)
    playerAchievements = pd.DataFrame(
        gamedays.models.PlayerAchievement.objects.filter(player=player).values()
    )
    Achievements = pd.DataFrame(gamedays.models.Achievement.objects.all().values())
    if not playerAchievements.empty:
        merge = pd.merge(
            Achievements, playerAchievements, left_on="id", right_on="achievement_id"
        )
        merge.drop(
            ["id_x", "id_y", "player_id", "achievement_id"], axis=1, inplace=True
        )
        game_dict = dict()

        tmp = []

        for index, item in Achievements.iterrows():
            tmp.append(item["name"])

        for a in merge.iterrows():
            if a[1].game_id not in game_dict.keys():
                game_dict[a[1].game_id] = {key: 0 for key in tmp}
                game_dict[a[1].game_id]["game"] = a[1].game_id
            game_dict[a[1].game_id][a[1]["name"]] += a[1].value

        result = []
        for x in game_dict.keys():
            result.append(game_dict[x])
    else:
        result = {}
    return render(
        request, "playerDetail.html", {"player": player, "achievements": result}
    )


def uploadplayerscsv(request, team_id):
    if request.user.is_authenticated is False or request.user.is_superuser is False:
        return redirect("login")
    if request.method == "GET":
        return render(request, "uploadplayerscsv.html")

    team = gamedays.models.Team.objects.filter(pk=team_id).first()
    csv_file = request.FILES.get("file")

    if csv_file is None or not csv_file.name.lower().endswith(".csv"):
        messages.error(request, _("teammanager.csv.not_a_csv_file"))
        return render(request, "uploadplayerscsv.html")
    if team is None:
        messages.error(request, _("teammanager.csv.team_not_found"))
        return render(request, "uploadplayerscsv.html")

    try:
        import_players(team, csv_file.read())
    except PlayerCsvError as error:
        if error.line is None:
            messages.error(request, _("teammanager.csv.unreadable"))
        else:
            messages.error(
                request, _("teammanager.csv.invalid_row") % {"line": error.line}
            )
        return render(request, "uploadplayerscsv.html")
    return redirect(teamdetail, team_id=team_id)


def showachievements(request):
    if request.user.is_authenticated is False or request.user.is_superuser is False:
        return redirect("login")
    achievements = pd.DataFrame(
        gamedays.models.Achievement.objects.all().values()
    ).to_json(orient="split")
    achievements = json.loads(achievements)
    return render(request, "showAchievements.html", {"achievements": achievements})
