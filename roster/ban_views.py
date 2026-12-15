"""Staff override and lift of a Wechselsperre (plan Phase 4).

Split from ``roster/views.py`` to keep that module inside the source-size
budget; the URLs point here directly.
"""

from django.contrib import messages
from django.contrib.auth.mixins import UserPassesTestMixin
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext
from django.views import View
from django.views.generic import UpdateView

from gamedays.models import SeasonLeagueTeam
from gamedays.service.season import current_league_ids
from roster.constants import ROSTER_TRANSFER_LIST
from roster.forms import BanOverrideForm
from roster.models import PlayerBan, Playerlist
from roster.service.history_service import RosterHistoryService
from roster.service.roster_authz import roster_league_edit_allowed
from roster.views import RosterEditGate, roster_url


class PlayerBanMixin(UserPassesTestMixin):
    """Lookup and league scope shared by the ban override and the lift.

    A ban is decided at league scope (``roster.edit``): the receiving team's
    league in the transfer's season when there is a transfer, else the
    player's current team league. The team account may not decide it.
    """

    def get_ban(self) -> PlayerBan:
        if not hasattr(self, "_ban"):
            self._ban = get_object_or_404(PlayerBan, pk=self.kwargs.get("pk"))
        return self._ban

    def ban_league(self):
        if not hasattr(self, "_ban_league"):
            ban = self.get_ban()
            league_id = None
            if ban.transfer_id:
                transfer = ban.transfer
                season_id = transfer.season_id or transfer.current_team.season_id
                if season_id is not None:
                    league_id = (
                        SeasonLeagueTeam.objects.filter(
                            teams=transfer.new_team_id, season_id=season_id
                        )
                        .order_by("league_id")
                        .values_list("league_id", flat=True)
                        .first()
                    )
                if league_id is None:
                    leagues = current_league_ids(transfer.new_team_id)
                    league_id = min(leagues) if leagues else None
            if league_id is None:
                team_id = (
                    Playerlist.objects.filter(
                        player_id=ban.player_id, left_on__isnull=True
                    )
                    .order_by("-pk")
                    .values_list("team_id", flat=True)
                    .first()
                )
                leagues = current_league_ids(team_id) if team_id else set()
                league_id = min(leagues) if leagues else None
            self._ban_league = league_id
        return self._ban_league

    def playerlist_of_ban(self):
        return (
            Playerlist.objects.filter(player_id=self.get_ban().player_id)
            .select_related("team")
            .order_by("-pk")
            .first()
        )

    def test_func(self):
        return roster_league_edit_allowed(self.request, self.ban_league())

    def get_success_url(self):
        row = (
            Playerlist.objects.filter(player_id=self.get_ban().player_id)
            .order_by("-pk")
            .values_list("team_id", flat=True)
            .first()
        )
        return roster_url(row) if row else reverse(ROSTER_TRANSFER_LIST)


class PlayerBanOverrideView(PlayerBanMixin, RosterEditGate, UpdateView):
    """Staff override of a ban: a new end date and a mandatory note."""

    model = PlayerBan
    form_class = BanOverrideForm
    template_name = "roster/forms/playerban_override_form.html"

    def get_object(self, queryset=None):
        return self.get_ban()

    def form_valid(self, form):
        response = super().form_valid(form)
        ban = self.object
        RosterHistoryService.record(
            actor=self.request.user,
            action="ban_overridden",
            player=ban.player,
            playerlist=self.playerlist_of_ban(),
            changes={"end": ban.end_date.isoformat() if ban.end_date else ""},
            note=ban.note,
        )
        messages.success(self.request, gettext("Sperre angepasst."))
        return response


class PlayerBanLiftView(PlayerBanMixin, RosterEditGate, View):
    """Staff lift of a ban: it stops applying from now on."""

    def post(self, request, pk):
        ban = self.get_ban()
        if ban.lifted_at is None:
            ban.lifted_at = timezone.now()
            ban.save(update_fields=["lifted_at"])
            RosterHistoryService.record(
                actor=request.user,
                action="ban_lifted",
                player=ban.player,
                playerlist=self.playerlist_of_ban(),
                changes={"rule": ban.rule_reference},
                note=ban.note,
            )
            messages.success(request, gettext("Sperre aufgehoben."))
        return redirect(self.get_success_url())
