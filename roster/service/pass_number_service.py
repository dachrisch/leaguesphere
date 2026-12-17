"""Pass-number changes (plan Phase 9): the team requests, the league decides.

A pass number belongs to the ``Player``, not to a roster row, so an approval
writes it there and every row of that player sees it. Two paths exist:

- the team (or its account) *requests* a new number with a reason; the league
  approves or rejects it, and only an approval changes the number;
- a Liga-Admin edits the number *directly* - privileged, no request, recorded
  in the history like any other edit.

Both paths lock the player row and the pending request inside one transaction,
so a stale decision cannot apply twice. Notifications are recorded, never
emailed (``NotificationService`` is the only backend).
"""

from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext

from roster.models import PassNumberChangeRequest, Player, Playerlist
from roster.service.history_service import RosterHistoryService
from roster.service.notification_service import NotificationService


class PassNumberError(Exception):
    """Base for a pass-number change the workflow refuses."""


class PassNumberRequestPending(PassNumberError):
    """One pending request per player at a time."""

    def __str__(self):
        return gettext("Für diesen Spieler ist bereits eine Passnummer beantragt.")


class PassNumberNotPending(PassNumberError):
    """The request was decided (or never existed) in the meantime."""

    def __str__(self):
        return gettext("Dieser Antrag wurde bereits entschieden.")


class PassNumberUnchanged(PassNumberError):
    """The requested number is already the player's number."""

    def __str__(self):
        return gettext("Die Passnummer ist bereits gesetzt.")


class PassNumberService:
    @staticmethod
    def pending_for(player) -> PassNumberChangeRequest | None:
        return (
            PassNumberChangeRequest.objects.filter(player=player, status="pending")
            .order_by("-pk")
            .first()
        )

    @staticmethod
    def row_for(player) -> Playerlist | None:
        """The newest roster row of the player, for the history entry."""
        return Playerlist.objects.filter(player_id=player.pk).order_by("-pk").first()

    def request(
        self, playerlist: Playerlist, number, note: str, actor
    ) -> PassNumberChangeRequest:
        """A team asks for a new number: nothing changes until the league decides."""
        number = str(number)
        with transaction.atomic():
            player = Player.objects.select_for_update().get(pk=playerlist.player_id)
            if str(player.pass_number) == number:
                raise PassNumberUnchanged()
            if PassNumberChangeRequest.objects.filter(
                player=player, status="pending"
            ).exists():
                raise PassNumberRequestPending()
            request = PassNumberChangeRequest.objects.create(
                player=player,
                requested_number=number,
                note=note,
                requested_by=actor,
            )
            RosterHistoryService.record(
                actor=actor,
                action="pass_number_requested",
                player=player,
                playerlist=playerlist,
                changes={
                    "pass_number": {"old": str(player.pass_number), "new": number}
                },
                note=note,
            )
            NotificationService.pass_number_requested(request, playerlist)
        return request

    def decide(
        self,
        request: PassNumberChangeRequest,
        actor,
        approve: bool,
        note: str = "",
    ) -> PassNumberChangeRequest:
        """The league approves (the number changes) or rejects."""
        with transaction.atomic():
            request = PassNumberChangeRequest.objects.select_for_update().get(
                pk=request.pk
            )
            if request.status != "pending":
                raise PassNumberNotPending()
            player = Player.objects.select_for_update().get(pk=request.player_id)
            request.status = "approved" if approve else "rejected"
            request.decided_by = actor
            request.decided_at = timezone.now()
            request.decision_note = note
            request.save(
                update_fields=[
                    "status",
                    "decided_by",
                    "decided_at",
                    "decision_note",
                ]
            )
            old = str(player.pass_number)
            if approve:
                player.pass_number = request.requested_number
                player.save(update_fields=["pass_number"])
            RosterHistoryService.record(
                actor=actor,
                action=("pass_number_approved" if approve else "pass_number_rejected"),
                player=player,
                playerlist=self.row_for(player),
                changes={
                    "pass_number": {
                        "old": old,
                        "new": request.requested_number if approve else old,
                    }
                },
                note=note or request.note,
            )
        return request

    def direct_edit(
        self, playerlist: Playerlist, number, actor, note: str = ""
    ) -> Player:
        """A privileged edit: the number changes without a request."""
        number = str(number)
        with transaction.atomic():
            player = Player.objects.select_for_update().get(pk=playerlist.player_id)
            old = str(player.pass_number)
            if old == number:
                raise PassNumberUnchanged()
            player.pass_number = number
            player.save(update_fields=["pass_number"])
            RosterHistoryService.record(
                actor=actor,
                action="updated",
                player=player,
                playerlist=playerlist,
                changes={"pass_number": {"old": old, "new": number}},
                note=note,
            )
        return player
