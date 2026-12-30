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


class PlayerChangeUnchanged(PassNumberError):
    """The requested state already matches the player."""

    def __str__(self):
        return gettext("Die Änderung entspricht dem aktuellen Stand.")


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
        return (
            Playerlist.objects.filter(player_id=player.pk)
            .select_related("team")
            .order_by("-pk")
            .first()
        )

    def request(
        self, playerlist: Playerlist, number, note: str, actor
    ) -> PassNumberChangeRequest:
        """A team asks for a new number: nothing changes until the league decides."""
        return self.request_change(
            playerlist,
            number=number,
            note=note,
            actor=actor,
        )

    def request_change(
        self,
        playerlist: Playerlist,
        *,
        number=None,
        jersey_number=None,
        foreigner_marker=None,
        has_youth_pass=None,
        note: str = "",
        actor,
    ) -> PassNumberChangeRequest:
        """Ask for a pass-number, jersey-number and/or marker change."""
        with transaction.atomic():
            player = Player.objects.select_for_update().get(pk=playerlist.player_id)
            old_number = str(player.pass_number)
            number_changed = number is not None and str(number) != old_number
            jersey_changed = (
                jersey_number is not None
                and int(jersey_number) != playerlist.jersey_number
            )
            marker_changes = {}
            if foreigner_marker is not None and bool(foreigner_marker) != bool(
                player.foreigner_marker
            ):
                marker_changes["foreigner_marker"] = bool(foreigner_marker)
            if has_youth_pass is not None and bool(has_youth_pass) != bool(
                player.has_youth_pass
            ):
                marker_changes["has_youth_pass"] = bool(has_youth_pass)
            if not number_changed and not jersey_changed and not marker_changes:
                if (
                    number is not None
                    and jersey_number is None
                    and foreigner_marker is None
                    and has_youth_pass is None
                ):
                    raise PassNumberUnchanged()
                raise PlayerChangeUnchanged()
            if PassNumberChangeRequest.objects.filter(
                player=player, status="pending"
            ).exists():
                raise PassNumberRequestPending()
            request = PassNumberChangeRequest.objects.create(
                player=player,
                playerlist=playerlist,
                requested_number=str(number) if number_changed else "",
                requested_jersey_number=(
                    int(jersey_number) if jersey_changed else None
                ),
                requested_foreigner_marker=marker_changes.get("foreigner_marker"),
                requested_has_youth_pass=marker_changes.get("has_youth_pass"),
                note=note,
                requested_by=actor,
            )
            if number_changed:
                RosterHistoryService.record(
                    actor=actor,
                    action="pass_number_requested",
                    player=player,
                    playerlist=playerlist,
                    changes={"pass_number": {"old": old_number, "new": str(number)}},
                    note=note,
                )
            if jersey_changed:
                RosterHistoryService.record(
                    actor=actor,
                    action="jersey_number_requested",
                    player=player,
                    playerlist=playerlist,
                    changes={
                        "jersey_number": {
                            "old": playerlist.jersey_number,
                            "new": int(jersey_number),
                        }
                    },
                    note=note,
                )
            if marker_changes:
                changes = {
                    field: {
                        "old": bool(getattr(player, field)),
                        "new": value,
                    }
                    for field, value in marker_changes.items()
                }
                RosterHistoryService.record(
                    actor=actor,
                    action="markers_requested",
                    player=player,
                    playerlist=playerlist,
                    changes=changes,
                    note=note,
                )
            NotificationService.player_change_requested(
                request, playerlist, actor=actor
            )
        return request

    def decide(
        self,
        request: PassNumberChangeRequest,
        actor,
        approve: bool,
        note: str = "",
    ) -> PassNumberChangeRequest:
        """The league approves (the changes apply) or rejects."""
        with transaction.atomic():
            request = (
                PassNumberChangeRequest.objects.select_for_update()
                .select_related("playerlist")
                .get(pk=request.pk)
            )
            if request.status != "pending":
                raise PassNumberNotPending()
            player = (
                Player.objects.select_for_update()
                .select_related("person")
                .get(pk=request.player_id)
            )
            request.player = player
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
            old_number = str(player.pass_number)
            old_markers = {
                field: bool(getattr(player, field))
                for field in ("foreigner_marker", "has_youth_pass")
            }
            old_jersey = (
                request.playerlist.jersey_number
                if request.playerlist is not None
                else None
            )
            updated_fields = []
            if approve:
                if request.requested_number:
                    player.pass_number = request.requested_number
                    updated_fields.append("pass_number")
                if request.requested_foreigner_marker is not None:
                    player.foreigner_marker = bool(request.requested_foreigner_marker)
                    updated_fields.append("foreigner_marker")
                if request.requested_has_youth_pass is not None:
                    player.has_youth_pass = bool(request.requested_has_youth_pass)
                    updated_fields.append("has_youth_pass")
                player.save(update_fields=updated_fields)
            playerlist = self.row_for(player)
            if request.requested_jersey_number is not None:
                target_row = request.playerlist or playerlist
                if approve and target_row is not None:
                    target_row.jersey_number = request.requested_jersey_number
                    target_row.save(update_fields=["jersey_number"])
                RosterHistoryService.record(
                    actor=actor,
                    action=(
                        "jersey_number_approved"
                        if approve
                        else "jersey_number_rejected"
                    ),
                    player=player,
                    playerlist=target_row or playerlist,
                    changes={
                        "jersey_number": {
                            "old": old_jersey,
                            "new": (
                                request.requested_jersey_number
                                if approve
                                else old_jersey
                            ),
                        }
                    },
                    note=note or request.note,
                )
            if request.requested_number:
                RosterHistoryService.record(
                    actor=actor,
                    action=(
                        "pass_number_approved" if approve else "pass_number_rejected"
                    ),
                    player=player,
                    playerlist=playerlist,
                    changes={
                        "pass_number": {
                            "old": old_number,
                            "new": (
                                request.requested_number if approve else old_number
                            ),
                        }
                    },
                    note=note or request.note,
                )
            marker_changes = {}
            if request.requested_foreigner_marker is not None:
                marker_changes["foreigner_marker"] = {
                    "old": old_markers["foreigner_marker"],
                    "new": (
                        bool(request.requested_foreigner_marker)
                        if approve
                        else old_markers["foreigner_marker"]
                    ),
                }
            if request.requested_has_youth_pass is not None:
                marker_changes["has_youth_pass"] = {
                    "old": old_markers["has_youth_pass"],
                    "new": (
                        bool(request.requested_has_youth_pass)
                        if approve
                        else old_markers["has_youth_pass"]
                    ),
                }
            if marker_changes:
                RosterHistoryService.record(
                    actor=actor,
                    action=("markers_approved" if approve else "markers_rejected"),
                    player=player,
                    playerlist=playerlist,
                    changes=marker_changes,
                    note=note or request.note,
                )
            NotificationService.player_change_decided(
                request, playerlist, actor, player=player
            )
        return request

    def direct_edit(
        self,
        playerlist: Playerlist,
        number,
        actor,
        note: str = "",
        foreigner_marker=None,
        has_youth_pass=None,
    ) -> Player:
        """A privileged edit: pass number and/or markers change directly."""
        with transaction.atomic():
            player = Player.objects.select_for_update().get(pk=playerlist.player_id)
            old_number = str(player.pass_number)
            changes = {}
            update_fields = []
            if number is not None and str(number) != old_number:
                changes["pass_number"] = {"old": old_number, "new": str(number)}
                player.pass_number = str(number)
                update_fields.append("pass_number")
            if foreigner_marker is not None and bool(foreigner_marker) != bool(
                player.foreigner_marker
            ):
                changes["foreigner_marker"] = {
                    "old": bool(player.foreigner_marker),
                    "new": bool(foreigner_marker),
                }
                player.foreigner_marker = bool(foreigner_marker)
                update_fields.append("foreigner_marker")
            if has_youth_pass is not None and bool(has_youth_pass) != bool(
                player.has_youth_pass
            ):
                changes["has_youth_pass"] = {
                    "old": bool(player.has_youth_pass),
                    "new": bool(has_youth_pass),
                }
                player.has_youth_pass = bool(has_youth_pass)
                update_fields.append("has_youth_pass")
            if not changes:
                raise PassNumberUnchanged()
            player.save(update_fields=update_fields)
            RosterHistoryService.record(
                actor=actor,
                action="updated",
                player=player,
                playerlist=playerlist,
                changes=changes,
                note=note,
            )
        return player
