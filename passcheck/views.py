from datetime import date

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import Http404
from django.shortcuts import render, redirect, get_object_or_404
from django.urls import reverse
from django.views import View
from django.views.generic import (
    CreateView,
    TemplateView,
    UpdateView,
    ListView,
)

from gamedays.models import Season, Team
from gamedays.service.team_repository_service import TeamRepositoryService
from gamedays.service.team_permission_decorators import get_user_request_permission
from core.serializer_utils import Obfuscator
from gamedays.service.team_permission import PermissionHelper
from .forms import (
    PlayerlistCreateForm,
    PlayerlistLeaveForm,
    PlayerlistUpdateForm,
    PlayerlistTransferForm,
)
from .models import Playerlist, PlayerlistTransfer
from .service.history_service import RosterHistoryService
from .service.passcheck_service import PasscheckService
from .service.roster_authz import (
    roster_edit_allowed,
    roster_read_allowed,
    roster_team_edit_allowed,
)
from .service.roster_season_service import RosterSeasonService
from .service.season_carryover_service import SeasonCarryoverService


class RosterView(View):
    """The roster of a team's current season (plan Phase 2).

    A team without any season keeps the legacy "current calendar year" roster
    and renders without a season selector, so old data never disappears.
    """

    template_name = "passcheck/roster_list.html"

    @get_user_request_permission
    def get(self, request, **kwargs):
        return self.render_roster(request, kwargs, self.get_season(request, **kwargs))

    def get_season(self, request, **kwargs):
        return None

    def render_roster(self, request, kwargs, season):
        team_id = kwargs.get("pk")
        passcheck_service = PasscheckService(
            user_permission=kwargs.get("user_permission")
        )
        try:
            roster_context = passcheck_service.get_roster(team_id, season)
        except ValueError:
            raise Http404(f"Team {team_id} not found")
        return render(request, self.template_name, {"pk": team_id, **roster_context})


class RosterSeasonView(RosterView):
    """The roster of one explicit season: ``team/<pk>/list/season/<id>/``."""

    def get_season(self, request, **kwargs):
        return get_object_or_404(Season, pk=kwargs["season_id"])


class RosterYearRedirectView(View):
    """Legacy ``team/<pk>/list/<year>/``: a year is no longer a roster scope.

    The year resolves to a ``Season`` by ``slug``; an unknown year falls back to
    the team's current season, and a team without any season goes to the plain
    roster URL. A valid team never 404s here.
    """

    def get(self, request, **kwargs):
        from passcheck.urls import (
            PASSCHECK_ROSTER_LIST,
            PASSCHECK_ROSTER_LIST_FOR_SEASON,
        )

        team = get_object_or_404(Team, pk=kwargs["pk"])
        season = Season.objects.filter(slug=str(kwargs["season"])).first()
        if season is None:
            season = RosterSeasonService.current_season(team)
        if season is None:
            return redirect(reverse(PASSCHECK_ROSTER_LIST, kwargs={"pk": team.pk}))
        return redirect(
            reverse(
                PASSCHECK_ROSTER_LIST_FOR_SEASON,
                kwargs={"pk": team.pk, "season_id": season.pk},
            )
        )


def carryover_summary(result):
    """The German summary the wizard reports after ``apply`` (plan §6)."""
    source = result["source_season"]
    parts = [
        (
            f"{result['created']} Spieler aus der {source.name} übernommen"
            if source is not None
            else f"{result['created']} Spieler übernommen"
        )
    ]
    if result["skipped_existing"]:
        parts.append(f"{result['skipped_existing']} waren bereits in dieser Saison")
    if result["skipped_conflict"]:
        collisions = ", ".join(
            f"#{number} {name}" for number, name in result["collisions"]
        )
        parts.append(
            f"{result['skipped_conflict']} wegen doppelter Trikotnummer "
            f"nicht übernommen ({collisions})"
        )
    return ". ".join(parts) + "."


class SeasonCarryoverView(UserPassesTestMixin, View):
    """The carry-over wizard: last season's active players into this season."""

    template_name = "passcheck/season_carryover.html"

    def test_func(self):
        self.team = get_object_or_404(Team, pk=self.kwargs["pk"])
        self.season = get_object_or_404(Season, pk=self.kwargs["season_id"])
        return roster_team_edit_allowed(self.request, self.team)

    def get(self, request, *args, **kwargs):
        candidates = SeasonCarryoverService.preview(self.team, self.season)
        return render(
            request,
            self.template_name,
            {
                "pk": self.team.pk,
                "team": self.team,
                "season": self.season,
                "source_season": SeasonCarryoverService.source_season(
                    self.team, self.season
                ),
                "candidates": candidates,
                "selected_count": sum(
                    1 for candidate in candidates if candidate.selected
                ),
            },
        )

    def post(self, request, *args, **kwargs):
        from passcheck.urls import PASSCHECK_ROSTER_LIST_FOR_SEASON

        result = SeasonCarryoverService.apply(
            self.team,
            self.season,
            request.POST.getlist("player"),
            request.user,
            date.today(),
        )
        messages.success(request, carryover_summary(result))
        return redirect(
            reverse(
                PASSCHECK_ROSTER_LIST_FOR_SEASON,
                kwargs={"pk": self.team.pk, "season_id": self.season.pk},
            )
        )


def build_message(action_msg, form):
    msg = (
        f"Player {action_msg}: #{form.instance.jersey_number} "
        f"{form.instance.player.person.first_name} {form.instance.player.person.last_name} "
        f"({form.instance.player.pass_number})"
    )
    return msg


def _requested_season_id(request):
    """The season a roster action was taken in: ``?season=<pk>`` or a hidden field."""
    raw = request.POST.get("season") or request.GET.get("season")
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def roster_url(request, team_id, season_id=None):
    """The roster URL the action came from (plan Phase 2).

    Acting on a player in an older season used to land on the team's *current*
    season. The season the row was shown in travels with the request — a
    ``?season=`` link or the reactivate form's hidden field — and falls back to
    the row's own season; a row without either still gets the plain roster URL.
    """
    from passcheck.urls import PASSCHECK_ROSTER_LIST, PASSCHECK_ROSTER_LIST_FOR_SEASON

    season_id = _requested_season_id(request) or season_id
    if not season_id:
        return reverse(PASSCHECK_ROSTER_LIST, kwargs={"pk": team_id})
    return reverse(
        PASSCHECK_ROSTER_LIST_FOR_SEASON,
        kwargs={"pk": team_id, "season_id": season_id},
    )


def roster_redirect(request, team_id, season_id=None):
    """A redirect to :func:`roster_url` — leave and reactivate answer with it."""
    return redirect(roster_url(request, team_id, season_id))


class PlayerlistCommonMixin(LoginRequiredMixin):
    template_name = "passcheck/forms/playerlist_form.html"
    model = Playerlist

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        try:
            team_id = Team.objects.get(name=self.request.user).pk
        except Team.DoesNotExist:
            team_id = None
        context["team_id"] = team_id
        return context

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["initial"]["user"] = self.request.user
        return kwargs


class PlayerlistCreateView(PlayerlistCommonMixin, UserPassesTestMixin, CreateView):
    form_class = PlayerlistCreateForm

    def form_valid(self, form):
        with transaction.atomic():
            response = super().form_valid(form)

            RosterHistoryService.record(
                actor=self.request.user,
                action="created",
                player=self.object.player,
                playerlist=self.object,
            )
        msg = build_message("erstellt", form)

        messages.success(self.request, msg)
        return response

    def get_success_url(self):
        from passcheck.urls import PASSCHECK_PLAYER_CREATE

        return reverse(PASSCHECK_PLAYER_CREATE)

    def handle_no_permission(self):
        if self.request.user.is_authenticated:
            from passcheck.urls import PASSCHECK_TEAM_NOT_EXISTENT

            return redirect(PASSCHECK_TEAM_NOT_EXISTENT)
        return super().handle_no_permission()

    def test_func(self):
        user = self.request.user
        try:
            Team.objects.get(name=user)
        except Team.DoesNotExist:
            if not user.is_staff:
                return False
        return True


class PlayerlistUpdateView(PlayerlistCommonMixin, UserPassesTestMixin, UpdateView):
    form_class = PlayerlistUpdateForm

    SNAPSHOT_FIELDS = (
        "first_name",
        "last_name",
        "year_of_birth",
        "sex",
        "jersey_number",
    )

    def get_object(self, queryset=None):
        obj = super().get_object(queryset=queryset)
        person = obj.player.person
        self._pre_save = {
            "first_name": person.first_name,
            "last_name": person.last_name,
            "year_of_birth": person.year_of_birth,
            "sex": person.sex,
            "jersey_number": obj.jersey_number,
        }
        return obj

    def form_valid(self, form):
        with transaction.atomic():
            response = super().form_valid(form)
            obj = self.object
            person = obj.player.person
            post_save = {
                "first_name": person.first_name,
                "last_name": person.last_name,
                "year_of_birth": person.year_of_birth,
                "sex": person.sex,
                "jersey_number": obj.jersey_number,
            }
            changes = {
                field: {"old": self._pre_save[field], "new": post_save[field]}
                for field in self.SNAPSHOT_FIELDS
                if self._pre_save[field] != post_save[field]
            }
            RosterHistoryService.record(
                actor=self.request.user,
                action="updated",
                player=obj.player,
                playerlist=obj,
                changes=changes,
            )

        msg = build_message("aktualisiert", form)

        messages.success(self.request, msg)
        return response

    def get_success_url(self):
        return roster_url(self.request, self.object.team_id, self.object.season_id)

    def test_func(self):
        try:
            player = Playerlist.objects.get(pk=self.kwargs.get("pk"))
        except Playerlist.DoesNotExist:
            return False
        return roster_edit_allowed(self.request, player)


class PlayerlistDeleteView(LoginRequiredMixin, View):
    """Legacy delete URL: no longer deletes; redirects to the leave flow."""

    def get(self, request, *args, **kwargs):
        playerlist = get_object_or_404(Playerlist, pk=kwargs.get("pk"))

        from passcheck.urls import PASSCHECK_PLAYER_LEAVE

        leave_url = reverse(PASSCHECK_PLAYER_LEAVE, kwargs={"pk": playerlist.pk})
        season_id = _requested_season_id(request)
        if season_id is not None:
            # Keep the return target: a legacy NULL-season row shown on an older
            # season page has nothing but this parameter to say where it came
            # from.
            leave_url = f"{leave_url}?season={season_id}"
        return redirect(leave_url)


class PlayerlistLeaveView(UserPassesTestMixin, View):
    template_name = "passcheck/forms/playerlist_leave_form.html"

    def test_func(self):
        self.playerlist = get_object_or_404(Playerlist, pk=self.kwargs.get("pk"))
        return roster_edit_allowed(self.request, self.playerlist)

    def _render(self, request, form):
        playerlist = self.playerlist
        return render(
            request,
            self.template_name,
            {
                "form": form,
                "object": playerlist,
                # The season the page was opened in, sanitised exactly like the
                # POST path: a junk ``?season=`` must not be reversed into a URL.
                "cancel_url": roster_url(
                    request, playerlist.team_id, playerlist.season_id
                ),
                "requested_season_id": _requested_season_id(request),
            },
        )

    def get(self, request, *args, **kwargs):
        return self._render(request, PlayerlistLeaveForm())

    def post(self, request, *args, **kwargs):
        playerlist = self.playerlist

        if playerlist.left_on is not None:
            # Already left: a retried/double-clicked POST must not re-date the
            # leave or append a second "Ausgetreten" entry.
            return roster_redirect(request, playerlist.team_id, playerlist.season_id)
        form = PlayerlistLeaveForm(request.POST)
        if form.is_valid():
            with transaction.atomic():
                playerlist.left_on = date.today()
                playerlist.left_reason = form.cleaned_data["reason"]
                playerlist.save(update_fields=["left_on", "left_reason"])
                RosterHistoryService.record(
                    actor=request.user,
                    action="left",
                    player=playerlist.player,
                    playerlist=playerlist,
                )
            messages.success(request, f"{playerlist} hat das Team verlassen")

            return roster_redirect(request, playerlist.team_id, playerlist.season_id)
        return self._render(request, form)


class PlayerlistReactivateView(UserPassesTestMixin, View):
    http_method_names = ["post"]

    def test_func(self):
        self.playerlist = get_object_or_404(Playerlist, pk=self.kwargs.get("pk"))
        return roster_edit_allowed(self.request, self.playerlist)

    def post(self, request, *args, **kwargs):
        playerlist = self.playerlist

        if playerlist.left_on is None:
            # Already active: a retried/double-clicked POST must not append a
            # second "Zurückgekehrt" entry.
            return roster_redirect(request, playerlist.team_id, playerlist.season_id)
        with transaction.atomic():
            playerlist.left_on = None
            playerlist.left_reason = ""
            playerlist.save(update_fields=["left_on", "left_reason"])
            RosterHistoryService.record(
                actor=request.user,
                action="reactivated",
                player=playerlist.player,
                playerlist=playerlist,
            )
        messages.success(request, f"{playerlist} wurde reaktiviert")

        return roster_redirect(request, playerlist.team_id, playerlist.season_id)


class PlayerlistHistoryView(UserPassesTestMixin, View):
    template_name = "passcheck/player_history.html"

    def test_func(self):
        self.playerlist = get_object_or_404(Playerlist, pk=self.kwargs.get("pk"))
        return roster_read_allowed(self.request, self.playerlist)

    def get(self, request, *args, **kwargs):
        playerlist = self.playerlist
        entries = playerlist.history.select_related("actor").all()
        return render(
            request,
            self.template_name,
            {
                "object": playerlist,
                "entries": entries,
                # Back to the season the history was opened from, not to the
                # team's current one.
                "roster_url": roster_url(
                    request, playerlist.team_id, playerlist.season_id
                ),
            },
        )


class PlayerlistTransferView(PlayerlistCommonMixin, UserPassesTestMixin, UpdateView):
    template_name = "passcheck/forms/playerlist_transfer_form.html"
    form_class = PlayerlistTransferForm

    def form_valid(self, form):
        response = super().form_valid(form)
        action_msg = "für Transfer registiert"
        if self.request.method == "POST":
            action_type = self.request.POST.get("action_type")
            if action_type == "approved":
                action_msg = "für Transfer genehmigt"
            elif action_type == "rejected":
                action_msg = "für Transfer abgelehnt"

            msg = build_message(action_msg, form)

            if action_type == "rejected":
                messages.warning(self.request, msg)
            else:
                messages.success(self.request, msg)

        return response

    def post(self, request, *args, **kwargs):
        # R0-5: a team account may start a transfer but never approve it (its
        # own or anybody's); approving stays with staff until R3-5 (D26).
        if request.POST.get("action_type") == "approved" and not request.user.is_staff:
            raise PermissionDenied
        return super().post(request, *args, **kwargs)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["action_type"] = self.request.POST.get("action_type")
        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["has_transfer_status"] = (
            context["object"].playerlisttransfer_set.filter(status="pending").exists()
        )
        return context

    def get_success_url(self):
        from passcheck.urls import PASSCHECK_TRANSFER_LIST

        return reverse(PASSCHECK_TRANSFER_LIST)

    def test_func(self):
        pk = self.kwargs.get("pk")
        if PlayerlistTransfer.objects.filter(
            status="approved", current_team=pk
        ).exists():
            return False
        try:
            player = Playerlist.objects.get(pk=pk)
        except Playerlist.DoesNotExist:
            return False
        return PermissionHelper.has_staff_or_user_permission(
            self.request, player.team_id
        )


class PasscheckPlayerGamesList(View):
    template_name = "passcheck/player_gamedays_list.html"

    def get(self, request, **kwargs):
        player_id = kwargs.get("pk")
        player = get_object_or_404(Playerlist, pk=player_id)
        user_permission = PermissionHelper.get_user_request_permission(
            self.request, player.team_id
        )
        passcheck_service = PasscheckService(user_permission=user_permission)
        return render(
            request,
            self.template_name,
            passcheck_service.get_player_gamedays(player_id),
        )


class TransferListView(ListView):
    model = PlayerlistTransfer
    template_name = "passcheck/playerlist_transfer_list.html"

    def get_queryset(self):
        queryset = super().get_queryset().filter(status="pending")
        user = self.request.user
        if not user.is_staff:
            for obj in queryset:
                obj.current_team.player.person.first_name = Obfuscator.obfuscate(
                    obj.current_team.player.person.first_name
                )
                obj.current_team.player.person.last_name = Obfuscator.obfuscate(
                    obj.current_team.player.person.last_name
                )

        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        from passcheck.urls import PASSCHECK_ROSTER_TRANSFER

        context["transfer_url"] = PASSCHECK_ROSTER_TRANSFER

        return context


class PasscheckView(TemplateView):
    template_name = "passcheck/index.html"


class AllTeamListView(View):
    """Team picker for passcheck (``passcheck/team/all/list/``)."""

    template_name = "team/all_teams_list.html"

    def get(self, request, **kwargs):
        all_teams = TeamRepositoryService.get_all_teams()
        context = {
            "object_list": all_teams,
            "app": kwargs.get("app"),
        }
        return render(request, self.template_name, context)
