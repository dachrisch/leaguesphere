"""Recorded notifications for roster workflows (plan Phase 3).

Email is an interface only: the single backend writes a ``NotificationRecord``
row instead of sending mail, so every notification is auditable and no SMTP
client is imported anywhere in the roster domain. The recipient is the
receiving league's staff address from ``LeagueSeasonConfig`` for the transfer's
season; without a configured address the record is kept with
``status="no_recipient"`` rather than dropped silently.
"""

from django.utils.translation import gettext

from gamedays.models import SeasonLeagueTeam
from league_table.models import LeagueSeasonConfig
from roster.models import NotificationRecord, PlayerlistTransfer


class RecordingBackend:
    """The only notification backend: write the record, send nothing."""

    def send(self, kind, recipient, subject, body) -> NotificationRecord:
        return NotificationRecord.objects.create(
            kind=kind,
            recipient=recipient,
            subject=subject,
            body=body,
            status="recorded" if recipient else "no_recipient",
        )


class NotificationService:
    backend = RecordingBackend()

    @staticmethod
    def recipient_for(transfer: PlayerlistTransfer) -> str:
        """The receiving league's staff address for the transfer's season.

        The receiving team's leagues are taken *in the transfer's own season*
        (``SeasonLeagueTeam``), not from its newest season: an older transfer
        must reach the league it belonged to back then, even if the team has
        moved on since. Empty when the transfer has no season, the team was
        not registered in a league that season, or the league configured no
        address.
        """
        if transfer.season_id is None:
            return ""
        league_ids = SeasonLeagueTeam.objects.filter(
            teams=transfer.new_team_id, season_id=transfer.season_id
        ).values_list("league_id", flat=True)
        return (
            LeagueSeasonConfig.objects.filter(
                league_id__in=league_ids, season_id=transfer.season_id
            )
            .exclude(staff_notification_email="")
            .order_by("pk")
            .values_list("staff_notification_email", flat=True)
            .first()
            or ""
        )

    @classmethod
    def transfer_initiated(cls, transfer: PlayerlistTransfer) -> NotificationRecord:
        player = transfer.current_team.player.person
        recipient = cls.recipient_for(transfer)
        return cls.backend.send(
            kind="transfer_initiated",
            recipient=recipient,
            subject=gettext("Transfer freigegeben: {player}").format(
                player=f"{player.first_name} {player.last_name}"
            ),
            body=gettext(
                "Der Transfer von {player} aus {current_team} zu {new_team} "
                "wurde freigegeben und wartet auf die Annahme durch das "
                "aufnehmende Team."
            ).format(
                player=f"{player.first_name} {player.last_name}",
                current_team=transfer.current_team.team.description,
                new_team=transfer.new_team.description,
            ),
        )

    @classmethod
    def transfer_decided(cls, transfer: PlayerlistTransfer) -> NotificationRecord:
        player = transfer.current_team.player.person
        recipient = cls.recipient_for(transfer)
        status = (
            gettext("angenommen")
            if transfer.status == "approved"
            else gettext("abgelehnt")
        )
        return cls.backend.send(
            kind="transfer_decided",
            recipient=recipient,
            subject=gettext("Transfer {status}: {player}").format(
                status=status, player=f"{player.first_name} {player.last_name}"
            ),
            body=gettext(
                "Der Transfer von {player} aus {current_team} zu {new_team} "
                "wurde {status}."
            ).format(
                player=f"{player.first_name} {player.last_name}",
                current_team=transfer.current_team.team.description,
                new_team=transfer.new_team.description,
                status=status,
            ),
        )
