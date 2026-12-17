"""Roster management views (moved out of passcheck in Phase R2).

Every view here reads and writes roster's own tables; passcheck keeps only the
verification app. The old ``/passcheck/…`` paths redirect to these (see
``passcheck/urls.py``), so bookmarks and the sitemap keep working.
"""

from datetime import date

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.functional import SimpleLazyObject
from django.utils.translation import gettext
from django.views import View
from django.views.generic import CreateView, TemplateView, UpdateView

from core.authz import can, decide, scopes_for
from core.authz.views import actor_for, refusal
from gamedays.models import Season, SeasonLeagueTeam, Team
from gamedays.service.season import current_league_ids
from gamedays.service.team_permission import PermissionHelper
from gamedays.service.team_permission_decorators import get_user_request_permission
from gamedays.service.team_repository_service import TeamRepositoryService
from roster.forms import (
    PlayerlistCreateForm,
    PlayerlistLeaveForm,
    PlayerlistTransferForm,
    PlayerlistUpdateForm,
)
from roster.gates import (
    RosterEditGate,
    RosterReadGate,
    RosterTransferGate,
    RowTeamObjectMixin,
    TeamObjectMixin,
    lazy_team,
)
from roster.models import PlayerHistoryEntry, Playerlist, PlayerlistTransfer
from roster.service.history_service import RosterHistoryService
from roster.service.repositories.playerlist_repository import TEAM_CHANGE
from roster.service.pass_number_service import PassNumberService
from roster.service.roster_authz import (
    roster_edit_allowed,
    roster_league_edit_allowed,
    roster_player_markers_editable,
    roster_read_allowed,
    roster_team_edit_allowed,
    transfer_accept_allowed,
    transfer_league_allowed,
    transfer_release_allowed,
)
from roster.service.roster_season_service import RosterSeasonService
from roster.service.roster_service import RosterService
from roster.service.season_carryover_service import SeasonCarryoverService
from roster.service.transfer_ban_service import TransferBanService
from roster.constants import (
    ROSTER_CARRYOVER,
    ROSTER_LIST,
    ROSTER_LIST_FOR_SEASON,
    ROSTER_PLAYER_CREATE,
    ROSTER_PLAYER_HISTORY,
    ROSTER_PLAYER_LEAVE,
    ROSTER_PLAYER_TRANSFER,
    ROSTER_PLAYER_UPDATE,
    ROSTER_TEAM_NOT_EXISTENT,
    ROSTER_TRANSFER_LIST,
)


class RosterView(RosterReadGate, View):
    """The roster of a team's current season.

    A team without any season keeps the legacy "current calendar year" roster
    and renders without a season selector, so old data never disappears.
    """

    template_name = "roster/roster_list.html"

    def get_can_object(self):
        return lazy_team(self.kwargs.get("pk"))

    @get_user_request_permission
    def get(self, request, **kwargs):
        return self.render_roster(request, kwargs, self.get_season(request, **kwargs))

    def get_season(self, request, **kwargs):
        return None

    def render_roster(self, request, kwargs, season):
        team_id = kwargs.get("pk")
        user_permission = kwargs.get("user_permission")
        roster_service = RosterService(user_permission=user_permission)
        try:
            roster_context = roster_service.get_roster(team_id, season)
        except ValueError:
            raise Http404(f"Team {team_id} not found")
        team = roster_context.pop("team_row")
        league_ids = current_league_ids(team_id)
        roster_context["can_manage_bans"] = roster_league_edit_allowed(
            request, min(league_ids) if league_ids else None
        )
        actor, league = actor_for(request)
        # R6-7 (D44): the roster actions follow roster.edit; while the rosters
        # area is off this is today's answer. A hidden action offers its
        # request instead, while the people area is on (None otherwise).
        allow_edit = decide(
            actor,
            "roster.edit",
            team,
            league,
            legacy=user_permission.is_user_or_staff,
        )
        request_access = None
        if not allow_edit:
            request_access = refusal(actor, "roster.edit", team, league)
            # No offer for a right the user holds: with the rosters area off
            # the page only shows the legacy answer, and that is today's page.
            if request_access is not None and can(actor, "roster.edit", team, league):
                request_access = None
        return render(
            request,
            self.template_name,
            {
                "pk": team_id,
                "allow_edit": allow_edit,
                "request_access": request_access,
                **roster_context,
            },
        )


class RosterSeasonView(RosterView):
    """The roster of one explicit season: ``team/<pk>/list/season/<id>/``."""

    def get_season(self, request, **kwargs):
        return get_object_or_404(Season, pk=kwargs["season_id"])


class RosterYearRedirectView(RosterReadGate, View):
    """Legacy ``team/<pk>/list/<year>/``: a year is no longer a roster scope.

    The year resolves to a ``Season`` by ``slug``; an unknown year falls back to
    the team's current season, and a team without any season goes to the plain
    roster URL. A valid team never 404s here.
    """

    def get_can_object(self):
        return lazy_team(self.kwargs.get("pk"))

    def get(self, request, **kwargs):
        team = get_object_or_404(Team, pk=kwargs["pk"])
        season = Season.objects.filter(slug=str(kwargs["season"])).first()
        if season is None:
            season = RosterSeasonService.current_season(team)
        if season is None:
            return redirect(reverse(ROSTER_LIST, kwargs={"pk": team.pk}))
        return redirect(
            reverse(
                ROSTER_LIST_FOR_SEASON,
                kwargs={"pk": team.pk, "season_id": season.pk},
            )
        )


def carryover_summary(result):
    """The German summary the wizard reports after ``apply``."""
    source = result["source_season"]
    parts = [
        (
            f"{result['created']} Spieler aus der {source.name} übernommen"
            if source is not None
            else f"{result['created']} Spieler übernommen"
        )
    ]
    if result["skipped_left"]:
        parts.append(f"{result['skipped_left']} nicht übernommen, weil ausgetreten")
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


class SeasonCarryoverView(UserPassesTestMixin, TeamObjectMixin, RosterEditGate, View):
    """The carry-over wizard: last season's active players into this season."""

    template_name = "roster/season_carryover.html"

    def test_func(self):
        if not hasattr(self, "_test_func_answer"):
            self.team = get_object_or_404(Team, pk=self.kwargs["pk"])
            self.season = get_object_or_404(Season, pk=self.kwargs["season_id"])
            self._test_func_answer = roster_team_edit_allowed(self.request, self.team)
        return self._test_func_answer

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
                "carry_count": sum(
                    1
                    for candidate in candidates
                    if not candidate.left and not candidate.already_present
                ),
                "left_count": sum(
                    1
                    for candidate in candidates
                    if candidate.left and not candidate.already_present
                ),
            },
        )

    def post(self, request, *args, **kwargs):
        result = SeasonCarryoverService.apply(
            self.team,
            self.season,
            request.user,
            date.today(),
        )
        messages.success(request, carryover_summary(result))
        return redirect(
            reverse(
                ROSTER_LIST_FOR_SEASON,
                kwargs={"pk": self.team.pk, "season_id": self.season.pk},
            )
        )


def build_message(action_msg, form):
    return (
        f"Player {action_msg}: #{form.instance.jersey_number} "
        f"{form.instance.player.person.first_name} {form.instance.player.person.last_name} "
        f"({form.instance.player.pass_number})"
    )


def roster_url(team_id, season_id=None, action=None):
    """The roster URL the action came from.

    Acting on a player in an older season used to land on the team's *current*
    season. The season the row was shown in travels with the request as a path
    segment on the action URLs and falls back to the row's own season; a row
    without either gets the plain roster URL.
    """
    if action is not None:
        # a player action: the season belongs in its own path segment
        if not season_id:
            return reverse(action, kwargs={"pk": team_id})
        return reverse(action, kwargs={"pk": team_id, "season_id": season_id})
    if not season_id:
        return reverse(ROSTER_LIST, kwargs={"pk": team_id})
    return reverse(
        ROSTER_LIST_FOR_SEASON,
        kwargs={"pk": team_id, "season_id": season_id},
    )


def roster_redirect(team_id, season_id=None):
    """A redirect to :func:`roster_url` — leave and reactivate answer with it."""
    return redirect(roster_url(team_id, season_id))


class PlayerlistCommonMixin(LoginRequiredMixin):
    template_name = "roster/forms/playerlist_form.html"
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


class PlayerlistCreateView(
    PlayerlistCommonMixin, UserPassesTestMixin, RosterEditGate, CreateView
):
    form_class = PlayerlistCreateForm

    def get_can_object(self):
        # no team in the URL: the staff ?team=, else the account's team (a
        # personal manager has none here, so the decision stays league scope)
        team_id = self.request.GET.get("team")
        if team_id and str(team_id).isdigit():
            return lazy_team(int(team_id))
        return SimpleLazyObject(
            lambda: Team.objects.filter(name=self.request.user).first()
        )

    def get_initial(self):
        initial = super().get_initial()
        team_id = self.request.GET.get("team")
        if self.request.user.is_staff and team_id and str(team_id).isdigit():
            team = Team.objects.filter(pk=int(team_id)).first()
            if team is not None:
                initial["team"] = team
        return initial

    def form_valid(self, form):
        with transaction.atomic():
            response = super().form_valid(form)
            RosterHistoryService.record(
                actor=self.request.user,
                action="created",
                player=self.object.player,
                playerlist=self.object,
            )
        messages.success(self.request, build_message("erstellt", form))
        return response

    def get_success_url(self):
        return reverse(ROSTER_PLAYER_CREATE)

    def handle_no_permission(self):
        if self.request.user.is_authenticated:
            return redirect(ROSTER_TEAM_NOT_EXISTENT)
        return super().handle_no_permission()

    def test_func(self):
        if not hasattr(self, "_test_func_answer"):
            user = self.request.user
            try:
                Team.objects.get(name=user)
                allowed = True
            except Team.DoesNotExist:
                allowed = user.is_staff
            self._test_func_answer = allowed
        return self._test_func_answer


class PlayerlistUpdateView(
    PlayerlistCommonMixin,
    UserPassesTestMixin,
    RowTeamObjectMixin,
    RosterEditGate,
    UpdateView,
):
    form_class = PlayerlistUpdateForm

    SNAPSHOT_FIELDS = (
        "first_name",
        "last_name",
        "year_of_birth",
        "sex",
        "jersey_number",
        "pass_number",
        "foreigner_marker",
        "has_youth_pass",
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
            "pass_number": str(obj.player.pass_number),
            "foreigner_marker": obj.player.foreigner_marker,
            "has_youth_pass": obj.player.has_youth_pass,
        }
        return obj

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["can_edit_markers"] = roster_player_markers_editable(
            self.request, self.object.team_id
        )
        return kwargs

    def form_valid(self, form):
        restricted = (
            form.restricted_changes() if hasattr(form, "restricted_changes") else {}
        )
        with transaction.atomic():
            response = super().form_valid(form)
            obj = self.object
            if restricted:
                PassNumberService().request_change(
                    obj,
                    number=restricted.get("pass_number"),
                    jersey_number=restricted.get("jersey_number"),
                    foreigner_marker=restricted.get("foreigner_marker"),
                    has_youth_pass=restricted.get("has_youth_pass"),
                    note=form.cleaned_data.get("change_note", "") or "",
                    actor=self.request.user,
                )
            person = obj.player.person
            post_save = {
                "first_name": person.first_name,
                "last_name": person.last_name,
                "year_of_birth": person.year_of_birth,
                "sex": person.sex,
                "jersey_number": obj.jersey_number,
                "pass_number": str(obj.player.pass_number),
                "foreigner_marker": obj.player.foreigner_marker,
                "has_youth_pass": obj.player.has_youth_pass,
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
        if restricted:
            messages.success(self.request, gettext("Änderungsantrag gestellt."))
        else:
            messages.success(self.request, build_message("aktualisiert", form))
        return response

    def get_success_url(self):
        return roster_url(
            self.object.team_id,
            self.kwargs.get("season_id") or self.object.season_id,
        )

    def test_func(self):
        if not hasattr(self, "_test_func_answer"):
            try:
                self.playerlist = Playerlist.objects.get(pk=self.kwargs.get("pk"))
            except Playerlist.DoesNotExist:
                self._test_func_answer = False
            else:
                self._test_func_answer = roster_edit_allowed(
                    self.request, self.playerlist
                )
        return self._test_func_answer


class PlayerlistDeleteView(
    LoginRequiredMixin,
    UserPassesTestMixin,
    RowTeamObjectMixin,
    RosterEditGate,
    View,
):
    """Legacy delete URL: no longer deletes; redirects to the leave flow.

    The redirect itself reveals nothing, but the gate keeps `roster.edit` on
    the path (RBAC R2-5 compares it in shadow; a `roster.read` grant must not
    reach it).
    """

    def test_func(self):
        if not hasattr(self, "_test_func_answer"):
            self.playerlist = get_object_or_404(Playerlist, pk=self.kwargs.get("pk"))
            self._test_func_answer = roster_edit_allowed(self.request, self.playerlist)
        return self._test_func_answer

    def get(self, request, *args, **kwargs):
        playerlist = get_object_or_404(Playerlist, pk=kwargs.get("pk"))
        return redirect(
            roster_url(
                playerlist.pk,
                kwargs.get("season_id") or playerlist.season_id,
                action=ROSTER_PLAYER_LEAVE,
            )
        )


class PlayerlistLeaveView(
    UserPassesTestMixin, RowTeamObjectMixin, RosterEditGate, View
):
    template_name = "roster/forms/playerlist_leave_form.html"

    def test_func(self):
        if not hasattr(self, "_test_func_answer"):
            self.playerlist = get_object_or_404(Playerlist, pk=self.kwargs.get("pk"))
            self._test_func_answer = roster_edit_allowed(self.request, self.playerlist)
        return self._test_func_answer

    def _render(self, request, form):
        playerlist = self.playerlist
        season_id = self.kwargs.get("season_id") or playerlist.season_id
        return render(
            request,
            self.template_name,
            {
                "form": form,
                "object": playerlist,
                # The season the page was opened in: the path segment only.
                "cancel_url": roster_url(playerlist.team_id, season_id),
            },
        )

    def get(self, request, *args, **kwargs):
        return self._render(request, PlayerlistLeaveForm())

    def post(self, request, *args, **kwargs):
        playerlist = self.playerlist

        if playerlist.left_on is not None:
            # Already left: a retried/double-clicked POST must not re-date the
            # leave or append a second "Ausgetreten" entry.
            return roster_redirect(
                playerlist.team_id,
                kwargs.get("season_id") or playerlist.season_id,
            )
        form = PlayerlistLeaveForm(request.POST)
        if form.is_valid():
            if form.cleaned_data["reason"] == TEAM_CHANGE:
                # A team change is a transfer, not a leave: recording it as a
                # leave here would close the row with no receiving team and lock
                # the player out of reactivation. Open the transfer form instead.
                messages.info(
                    request,
                    f"{playerlist} wechselt das Team: bitte den Transfer starten.",
                )
                return redirect(
                    roster_url(
                        playerlist.pk,
                        kwargs.get("season_id") or playerlist.season_id,
                        action=ROSTER_PLAYER_TRANSFER,
                    )
                )
            with transaction.atomic():
                playerlist.left_on = timezone.localdate()
                playerlist.left_reason = form.cleaned_data["reason"]
                playerlist.save(update_fields=["left_on", "left_reason"])
                RosterHistoryService.record(
                    actor=request.user,
                    action="left",
                    player=playerlist.player,
                    playerlist=playerlist,
                )
            messages.success(request, f"{playerlist} hat das Team verlassen")
            return roster_redirect(
                playerlist.team_id,
                kwargs.get("season_id") or playerlist.season_id,
            )
        return self._render(request, form)


class PlayerlistReactivateView(
    UserPassesTestMixin, RowTeamObjectMixin, RosterEditGate, View
):
    http_method_names = ["post"]

    def test_func(self):
        if not hasattr(self, "_test_func_answer"):
            self.playerlist = get_object_or_404(Playerlist, pk=self.kwargs.get("pk"))
            self._test_func_answer = roster_edit_allowed(self.request, self.playerlist)
        return self._test_func_answer

    def post(self, request, *args, **kwargs):
        playerlist = self.playerlist

        if playerlist.left_on is None:
            # Already active: a retried/double-clicked POST must not append a
            # second "Zurückgekehrt" entry.
            return roster_redirect(
                playerlist.team_id,
                kwargs.get("season_id") or playerlist.season_id,
            )
        if PlayerlistTransfer.objects.filter(
            current_team=playerlist, status="approved"
        ).exists():
            # The player really moved to another team: reactivating this row
            # would put one player on two rosters. The player has to be traded
            # back. (A "team_change" leave without a transfer is not locked:
            # that was a leave recorded before the transfer flow took over.)
            messages.warning(
                request,
                f"{playerlist} ist per Transfer gewechselt und kann nicht reaktiviert "
                f"werden. Bitte zurücktransferieren.",
            )
            return roster_redirect(
                playerlist.team_id,
                kwargs.get("season_id") or playerlist.season_id,
            )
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
        return roster_redirect(
            playerlist.team_id,
            kwargs.get("season_id") or playerlist.season_id,
        )


HISTORY_FIELD_LABELS = {
    "first_name": "Vorname",
    "last_name": "Nachname",
    "year_of_birth": "Geburtsjahr",
    "sex": "Geschlecht",
    "jersey_number": "Trikotnummer",
    "pass_number": "Passnummer",
    "status": "Status",
    "foreigner_marker": "A-Kennzeichnung",
    "has_youth_pass": "Jugendpass",
}


def history_changes(entry):
    """One change's entries as `(label, old, new)` for the history page.

    `changes` stores model field names (that is what the writer knows); the
    page shows the German label a reader recognises. A workflow event has no
    old value: its payload is a plain value (a team name, a flag), so it is
    shown as the new value with an empty old one.
    """
    return [
        (
            HISTORY_FIELD_LABELS.get(name, name),
            change.get("old") if isinstance(change, dict) else "",
            change.get("new") if isinstance(change, dict) else change,
        )
        for name, change in (entry.changes or {}).items()
    ]


class PlayerlistHistoryView(
    UserPassesTestMixin, RowTeamObjectMixin, RosterReadGate, View
):
    template_name = "roster/player_history.html"

    def test_func(self):
        # The read gate above answers with the page's public rule, so nothing
        # else calls this: no memo needed.
        self.playerlist = get_object_or_404(Playerlist, pk=self.kwargs.get("pk"))
        return roster_read_allowed(self.request, self.playerlist)

    def get(self, request, *args, **kwargs):
        playerlist = self.playerlist
        # History belongs to the player, not to one roster row: a transfer
        # closes a row and opens a new one, and both sides' entries stay
        # readable from either row.
        entries = list(
            PlayerHistoryEntry.objects.filter(player=playerlist.player)
            .select_related("actor", "playerlist__team", "playerlist__season")
            .all()
        )
        for entry in entries:
            entry.changes_display = history_changes(entry)
        return render(
            request,
            self.template_name,
            {
                "object": playerlist,
                "entries": entries,
                # Back to the season the history was opened from, not to the
                # team's current one.
                "roster_url": roster_url(
                    playerlist.team_id,
                    self.kwargs.get("season_id") or playerlist.season_id,
                ),
            },
        )


class PlayerlistTransferView(
    PlayerlistCommonMixin, UserPassesTestMixin, RosterTransferGate, UpdateView
):
    template_name = "roster/forms/playerlist_transfer_form.html"
    form_class = PlayerlistTransferForm

    def form_valid(self, form):
        # Only a POST reaches form_valid (UpdateView), so the action is always known.
        response = super().form_valid(form)
        action_type = self.request.POST.get("action_type")
        action_msg = "für Transfer initialisiert"
        if action_type in ("approved", "league_approve"):
            action_msg = "für Transfer genehmigt"
        elif action_type == "rejected":
            action_msg = "für Transfer abgelehnt"
        msg = build_message(action_msg, form)
        if action_type == "rejected":
            messages.warning(self.request, msg)
        else:
            messages.success(self.request, msg)
        return response

    def pending_transfer(self) -> PlayerlistTransfer | None:
        if not hasattr(self, "_pending_transfer"):
            self._pending_transfer = (
                PlayerlistTransfer.objects.filter(
                    current_team_id=self.kwargs.get("pk"), status="pending"
                )
                .order_by("-pk")
                .first()
            )
        return self._pending_transfer

    def decision_league(self):
        """The league a transfer decision is scoped to.

        ``core.authz`` matches an explicit league grant against the league it
        is given: with ``league=None`` and a decision that has no object (the
        Liga-Admin override), the grant can never match. A pending transfer is
        scoped to the receiving team's league in the transfer's season (the
        league that owns the acceptance); without one, to the player's team's
        current league.
        """
        if not hasattr(self, "_decision_league"):
            league_id = None
            pending = self.pending_transfer()
            if pending is not None:
                if pending.season_id is not None:
                    league_id = (
                        SeasonLeagueTeam.objects.filter(
                            teams=pending.new_team_id,
                            season_id=pending.season_id,
                        )
                        .order_by("league_id")
                        .values_list("league_id", flat=True)
                        .first()
                    )
                if league_id is None:
                    league_ids = current_league_ids(pending.new_team_id)
                    league_id = min(league_ids) if league_ids else None
            if league_id is None:
                league_ids = current_league_ids(self.player.team_id)
                league_id = min(league_ids) if league_ids else None
            self._decision_league = league_id
        return self._decision_league

    def post(self, request, *args, **kwargs):
        # D26 (amended 2026-12-16): the sending side releases, the receiving
        # side may reject, and only a Liga-Admin approves or rejects at league
        # scope. The gate in test_func says *someone* may act; this says
        # *this action* is theirs.
        action = request.POST.get("action_type")
        player = get_object_or_404(Playerlist, pk=self.kwargs.get("pk"))
        pending = self.pending_transfer()
        league = self.decision_league()
        if action == "pending":
            allowed = transfer_release_allowed(request, player, league)
        elif action in ("approved", "league_approve"):
            allowed = transfer_league_allowed(request, league)
        elif action == "rejected":
            allowed = transfer_league_allowed(request, league) or (
                pending is not None
                and (
                    transfer_accept_allowed(request, pending.new_team, league)
                    or transfer_release_allowed(request, player, league)
                )
            )
        else:
            allowed = False
        if not allowed:
            raise PermissionDenied
        return super().post(request, *args, **kwargs)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["action_type"] = self.request.POST.get("action_type")
        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        pending = self.pending_transfer()
        league = self.decision_league()
        context["pending_transfer"] = pending
        context["ban_quote"] = (
            TransferBanService(pending).quote() if pending is not None else None
        )
        context["deadline_verdict"] = getattr(
            context.get("form"), "deadline_verdict", None
        )
        context["can_league_decide"] = transfer_league_allowed(self.request, league)
        return context

    def get_success_url(self):
        return reverse(ROSTER_TRANSFER_LIST)

    def get_can_object(self):
        # one object cannot express both sides (giving releases, receiving
        # rejects, the league decides): decide on the side the actor holds
        return SimpleLazyObject(self._transfer_side)

    def _transfer_side(self):
        giving = self.player.team
        pending = self.pending_transfer()
        if pending is None:
            return giving
        actor, _ = actor_for(self.request)
        held = scopes_for(actor, "transfer.approve")
        for team in (giving, pending.new_team):
            if team.pk in held.team_ids or held.league_ids & set(
                current_league_ids(team.pk)
            ):
                return team
        return giving

    def test_func(self):
        if not hasattr(self, "_test_func_answer"):
            try:
                self.player = Playerlist.objects.get(pk=self.kwargs.get("pk"))
            except Playerlist.DoesNotExist:
                self._test_func_answer = False
            else:
                pending = self.pending_transfer()
                league = self.decision_league()
                self._test_func_answer = transfer_release_allowed(
                    self.request, self.player, league
                ) or (
                    pending is not None
                    and (
                        transfer_accept_allowed(self.request, pending.new_team, league)
                        or transfer_league_allowed(self.request, league)
                    )
                )
        return self._test_func_answer


class RosterPlayerGamesList(RosterReadGate, View):
    template_name = "roster/player_gamedays_list.html"

    def playerlist(self):
        """The row once per request: the gate and the page share the lookup."""
        if not hasattr(self, "_playerlist"):
            self._playerlist = (
                Playerlist.objects.select_related("team")
                .filter(pk=self.kwargs.get("pk"))
                .first()
            )
        return self._playerlist

    def get_can_object(self):
        return SimpleLazyObject(lambda: getattr(self.playerlist(), "team", None))

    def get(self, request, **kwargs):
        player_id = kwargs.get("pk")
        player = self.playerlist()
        if player is None:
            raise Http404(f"Playerlist {player_id} not found")
        user_permission = PermissionHelper.get_user_request_permission(
            self.request, player.team_id
        )
        roster_service = RosterService(user_permission=user_permission)
        return render(
            request,
            self.template_name,
            roster_service.player_gamedays(player_id),
        )


class RosterTeamNotExistentView(TemplateView):
    """The public page telling an account that its team does not exist yet."""

    public_read = True
    template_name = "roster/team-not-existent.html"


class AllTeamListView(RosterReadGate, View):
    """Team picker (``roster/team/all/list/``): any roster.read scope."""

    template_name = "team/all_teams_list.html"
    any_scope = True

    def get(self, request, **kwargs):
        all_teams = TeamRepositoryService.get_all_teams()
        context = {
            "object_list": all_teams,
            "app": kwargs.get("app"),
        }
        return render(request, self.template_name, context)
