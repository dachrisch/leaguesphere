"""The transfer inbox page (split from roster/views.py to keep that module small)."""

from django.views.generic import ListView

from core.authz import decide
from core.serializer_utils import Obfuscator
from gamedays.permissions import authz_actor
from roster.constants import ROSTER_PLAYER_TRANSFER
from roster.models import PlayerlistTransfer
from roster.service.transfer_ban_service import TransferBanService
from roster.gates import RosterReadGate


class TransferListView(RosterReadGate, ListView):
    model = PlayerlistTransfer
    template_name = "roster/playerlist_transfer_list.html"
    # A transfer inbox spans teams: any roster.read scope opens it, and the
    # row masking above decides whose names a reader sees (D26).
    any_scope = True

    STATUS_TABS = ("pending", "approved", "rejected", "all")

    def status(self):
        status = self.kwargs.get("status", "pending")
        return status if status in self.STATUS_TABS else "pending"

    def get_queryset(self):
        queryset = super().get_queryset()
        if self.status() != "all":
            queryset = queryset.filter(status=self.status())
        # The inbox renders the player, both teams and the person per row: join
        # them so the query count does not grow with the number of transfers.
        queryset = queryset.select_related(
            "current_team__player__person",
            "current_team__team",
            "new_team__club",
            "approved_by",
        ).order_by("-pk")
        user = self.request.user
        # R3-7: a transfer's player names show to whoever may approve either
        # side (D26): transfer.approve on the receiving or the giving team,
        # decided once per team of the page; staff while off.
        actor = authz_actor(self.request)
        approves = {}

        def may_approve(team):
            if team.pk not in approves:
                approves[team.pk] = decide(
                    actor, "transfer.approve", team, legacy=lambda: user.is_staff
                )
            return approves[team.pk]

        for obj in queryset:
            obj.may_decide = may_approve(obj.new_team) or may_approve(
                obj.current_team.team
            )
            if obj.approved_by_id:
                username = obj.approved_by.username
                obj.approver_display = (
                    username
                    if user.is_authenticated
                    else Obfuscator.obfuscate(username)
                )
            if not obj.may_decide:
                obj.current_team.player.person.first_name = Obfuscator.obfuscate(
                    obj.current_team.player.person.first_name
                )
                obj.current_team.player.person.last_name = Obfuscator.obfuscate(
                    obj.current_team.player.person.last_name
                )
        # The ban preview of the open transfers: one preloaded quote pass, so
        # the inbox query count does not grow with the number of rows.
        pending = [obj for obj in queryset if obj.status == "pending"]
        if pending:
            quotes = TransferBanService.quotes([obj for obj in pending])
            for obj in pending:
                obj.ban_quote = quotes[obj.pk]
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["transfer_url"] = ROSTER_PLAYER_TRANSFER
        context["status"] = self.status()
        context["status_tabs"] = self.STATUS_TABS
        context["status_url_name"] = "roster-transfer-status"
        return context
