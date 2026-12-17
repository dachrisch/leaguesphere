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
    def recipient_for_season(team_id, season_id) -> str:
        """The team's league staff address in one season.

        The team's leagues are taken *in that season* (``SeasonLeagueTeam``),
        not from its newest season: an older row must reach the league it
        belonged to back then, even if the team has moved on since. Empty when
        there is no season, the team was not registered in a league that
        season, or the league configured no address.
        """
        if season_id is None:
            return ""
        league_ids = SeasonLeagueTeam.objects.filter(
            teams=team_id, season_id=season_id
        ).values_list("league_id", flat=True)
        return (
            LeagueSeasonConfig.objects.filter(
                league_id__in=league_ids, season_id=season_id
            )
            .exclude(staff_notification_email="")
            .order_by("pk")
            .values_list("staff_notification_email", flat=True)
            .first()
            or ""
        )

    @staticmethod
    def recipient_for(transfer: PlayerlistTransfer) -> str:
        """The receiving league's staff address for the transfer's season."""
        return NotificationService.recipient_for_season(
            transfer.new_team_id, transfer.season_id
        )

    @classmethod
    def transfer_initiated(cls, transfer: PlayerlistTransfer) -> NotificationRecord:
        player = transfer.current_team.player.person
        recipient = cls.recipient_for(transfer)
        return cls.backend.send(
            kind="transfer_initiated",
            recipient=recipient,
            subject=gettext("Transfer initialisiert: {player}").format(
                player=f"{player.first_name} {player.last_name}"
            ),
            body=gettext(
                "Der Transfer von {player} aus {current_team} zu {new_team} "
                "wurde initialisiert und wartet auf die Genehmigung durch die "
                "Liga."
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
            gettext("genehmigt")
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

    @classmethod
    def pass_number_requested(cls, request_row, playerlist) -> NotificationRecord:
        """A team asked for a new pass number: tell the league that owns it."""
        person = request_row.player.person
        recipient = cls.recipient_for_season(playerlist.team_id, playerlist.season_id)
        return cls.backend.send(
            kind="pass_number_requested",
            recipient=recipient,
            subject=gettext("Passnummer beantragt: {player}").format(
                player=f"{person.first_name} {person.last_name}"
            ),
            body=gettext(
                "Für {player} ({team}) wurde die Passnummer {number} "
                "beantragt. Bitte im Kader entscheiden."
            ).format(
                player=f"{person.first_name} {person.last_name}",
                team=playerlist.team.description,
                number=request_row.requested_number,
            ),
        )
