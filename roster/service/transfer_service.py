"""Two-sided transfers (D26, plan Phase 3; completion is Liga-only since 2026-12-16).

State machine on ``PlayerlistTransfer``::

    (none)  --initiate(confirmed=True)-->  pending   (released: team_confirmed_at)
    pending --league_approve(note)---->  approved  (approved_by, player moves)
    pending --reject(note)------------>  rejected  (approved_by + note, no move)

``pending`` covers both "waiting for the release" (older rows without a
``team_confirmed_at``) and "released, waiting for the Liga decision": the
release is a stamp, not a state, matching the transfer row's completion rule.
The owner decided on 2026-12-16 that only a Liga-Admin completes a transfer;
the receiving team's manager no longer accepts it (they may still reject).

Every state change locks the transfer row (and, when the player moves, the
source roster row) with ``SELECT … FOR UPDATE`` and re-checks the status inside
the transaction, so two actors deciding the same pending transfer cannot both
move the player. The history entry and the recorded notification are written
inside the same transaction: a failed write rolls the whole decision back.
"""

from django.contrib.auth.models import User
from django.db import transaction
from django.utils import timezone

from gamedays.models import Team
from roster.models import Playerlist, PlayerlistTransfer
from roster.service.history_service import RosterHistoryService
from roster.service.notification_service import NotificationService
from roster.service.repositories.playerlist_repository import PlayerlistRepository
from roster.service.repositories.transfer_repository import TransferRepository
from roster.service.roster_season_service import RosterSeasonService
from roster.service.transfer_ban_service import TransferBanService
from roster.service.transfer_deadline_service import TransferDeadlineService


class TransferError(Exception):
    """Base for a transfer the workflow refuses."""


class TransferReleaseNotConfirmed(TransferError):
    """The sending side must confirm the Landesverband was informed."""


class TransferAlreadyPending(TransferError):
    """One pending transfer per roster row at a time."""


class TransferNotPending(TransferError):
    """The transfer was decided (or never existed) in the meantime."""


class TransferSourceInactive(TransferError):
    """A row that already left cannot start another transfer."""


class TransferDeadlinePassed(TransferError):
    """§60b: after the Wechselschluss only a hardship transfer is possible."""


class TransferService:
    def __init__(
        self,
        playerlist: Playerlist,
        new_team: Team,
        user: User,
        note: str | None = None,
    ):
        self.playerlist = playerlist
        self.new_team = new_team
        self.user = user
        self.note = note

    # -- helpers -----------------------------------------------------------

    def _lock_pending(self) -> PlayerlistTransfer:
        transfer = (
            PlayerlistTransfer.objects.select_for_update()
            .filter(current_team_id=self.playerlist.pk, status="pending")
            .order_by("-pk")
            .first()
        )
        if transfer is None:
            raise TransferNotPending(
                "No pending transfer for this roster row (already decided?)."
            )
        return transfer

    @staticmethod
    def _target_season(playerlist: Playerlist, new_team):
        """The season the receiving row belongs to.

        The transfer starts in the giving team's current season (a legacy row
        keeps the newer season it has been playing in); if the receiving team
        already has a newer season, the player moves into that newer season so
        they show up on the receiving team's current roster.
        """
        target = playerlist.season
        source_current = RosterSeasonService.current_season(playerlist.team_id)
        if source_current is not None and (
            target is None or source_current.slug > target.slug
        ):
            target = source_current
        receiving_current = RosterSeasonService.current_season(new_team.pk)
        if receiving_current is not None and (
            target is None or receiving_current.slug > target.slug
        ):
            target = receiving_current
        return target

    @staticmethod
    def _move_player(source: Playerlist, transfer: PlayerlistTransfer) -> Playerlist:
        """Close the giving row and open the receiving one.

        Both dates are German business dates (``timezone.localdate``), the same
        convention as the leave form. The new row keeps the transfer's season
        (the season the source row was in when it was released); a season-less
        legacy row stays season-less.
        """
        today = timezone.localdate()
        PlayerlistRepository.update_left_on(source, today)
        return PlayerlistRepository.create(
            team=transfer.new_team,
            player=source.player,
            jersey_number=None,
            sideline_role=source.sideline_role,
            joined_on=today,
            season=transfer.season or source.season,
        )

    # -- the four operations ----------------------------------------------

    def initiate(self, confirmed: bool) -> PlayerlistTransfer:
        """The sending manager releases the player (Landesverband confirmed)."""
        if not confirmed:
            raise TransferReleaseNotConfirmed(
                "The Landesverband confirmation is required to release."
            )
        with transaction.atomic():
            playerlist = Playerlist.objects.select_for_update().get(
                pk=self.playerlist.pk
            )
            if playerlist.left_on is not None:
                raise TransferSourceInactive("This roster row already left.")
            if PlayerlistTransfer.objects.filter(
                current_team=playerlist, status="pending"
            ).exists():
                raise TransferAlreadyPending(
                    "A transfer for this roster row is already pending."
                )
            transfer = TransferRepository.create(
                current_team=playerlist,
                new_team=self.new_team,
                season=self._target_season(playerlist, self.new_team),
                initiated_by=self.user,
                team_confirmed_at=timezone.now(),
                release_note=self.note or "",
            )
            RosterHistoryService.record(
                actor=self.user,
                action="transfer_release_confirmed",
                player=playerlist.player,
                playerlist=playerlist,
                changes={"new_team": self.new_team.description},
                note=self.note or "",
            )
            NotificationService.transfer_initiated(transfer)
        return transfer

    def league_approve(
        self, note: str = "", hardship_note: str = ""
    ) -> PlayerlistTransfer:
        """A Liga-Admin approves: the player moves (the only completion path).

        §60b: after the season's Wechselschluss the approval is refused unless
        the Liga records a hardship reason - that reason is the override.
        """
        with transaction.atomic():
            transfer = self._lock_pending()
            verdict = TransferDeadlineService(transfer).verdict()
            if verdict.passed and not hardship_note:
                raise TransferDeadlinePassed(verdict.reason)
            source = Playerlist.objects.select_for_update().get(
                pk=transfer.current_team_id
            )
            now = timezone.now()
            transfer.status = "approved"
            transfer.approved_by = self.user
            transfer.approval_date = now
            transfer.note = note
            if hardship_note:
                transfer.hardship_note = hardship_note
            transfer.save(
                update_fields=[
                    "status",
                    "approved_by",
                    "approval_date",
                    "note",
                    "hardship_note",
                ]
            )
            moved = self._move_player(source, transfer)
            TransferBanService(transfer).create_ban(actor=self.user, playerlist=moved)
            RosterHistoryService.record(
                actor=self.user,
                action="transferred",
                player=source.player,
                playerlist=moved,
                changes={"status": {"old": "offen", "new": "genehmigt"}},
                note=note,
            )
            NotificationService.transfer_decided(transfer)
        return transfer

    def reject(self, note: str = "") -> PlayerlistTransfer:
        """Either side (or the league) declines: no move."""
        with transaction.atomic():
            transfer = self._lock_pending()
            now = timezone.now()
            transfer.status = "rejected"
            transfer.approved_by = self.user
            transfer.approval_date = now
            transfer.note = note
            transfer.save(
                update_fields=["status", "approved_by", "approval_date", "note"]
            )
            RosterHistoryService.record(
                actor=self.user,
                action="transfer_rejected",
                player=transfer.current_team.player,
                playerlist=transfer.current_team,
                note=note,
            )
            NotificationService.transfer_decided(transfer)
        return transfer

    # -- compatibility dispatcher ----------------------------------------

    TRANSFER_ACTIONS = ("pending", "approved", "rejected", "league_approve")

    def handle_transfer(self, status="pending", confirmed=False, hardship_note=""):
        """Dispatch the form's action name to the operations.

        ``pending``/``approved``/``rejected`` are the names the pre-D26 form
        posted; they map to release / league approve / reject. ``accept`` is no
        longer an action (owner decision 2026-12-16: the Liga completes).
        """
        if status == "pending":
            return self.initiate(confirmed=confirmed)
        if status == "approved":
            return self.league_approve(
                note=self.note or "", hardship_note=hardship_note
            )
        if status == "rejected":
            return self.reject(note=self.note or "")
        if status == "league_approve":
            return self.league_approve(
                note=self.note or "", hardship_note=hardship_note
            )
        raise ValueError(f"Unknown transfer action: {status}")
