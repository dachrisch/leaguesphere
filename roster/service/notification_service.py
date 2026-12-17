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

    @staticmethod
    def _change_summary(request_row) -> str:
        parts = []
        if request_row.requested_number:
            parts.append(
                gettext("Passnummer {number}").format(
                    number=request_row.requested_number
                )
            )
        if request_row.requested_jersey_number is not None:
            parts.append(
                gettext("Trikotnummer {number}").format(
                    number=request_row.requested_jersey_number
                )
            )
        if request_row.requested_foreigner_marker is not None:
            parts.append(
                gettext("A-Kennzeichnung {value}").format(
                    value=(
                        gettext("ja")
                        if request_row.requested_foreigner_marker
                        else gettext("nein")
                    )
                )
            )
        if request_row.requested_has_youth_pass is not None:
            parts.append(
                gettext("Jugendpass {value}").format(
                    value=(
                        gettext("ja")
                        if request_row.requested_has_youth_pass
                        else gettext("nein")
                    )
                )
            )
        return ", ".join(parts)

    @classmethod
    def player_change_requested(cls, request_row, playerlist) -> NotificationRecord:
        """A team asked for a pass-number or marker change: tell the league."""
        person = request_row.player.person
        recipient = cls.recipient_for_season(playerlist.team_id, playerlist.season_id)
        if request_row.requested_number:
            kind = "pass_number_requested"
            subject_prefix = gettext("Passnummer beantragt: {player}")
        elif (
            request_row.requested_jersey_number is not None
            and not request_row.requests_markers
        ):
            kind = "jersey_number_requested"
            subject_prefix = gettext("Trikotnummer beantragt: {player}")
        elif request_row.requests_markers:
            kind = "markers_requested"
            subject_prefix = gettext("Kennzeichnungen beantragt: {player}")
        else:
            kind = "player_change_requested"
            subject_prefix = gettext("Änderung beantragt: {player}")
        summary = cls._change_summary(request_row)
        return cls.backend.send(
            kind=kind,
            recipient=recipient,
            subject=subject_prefix.format(
                player=f"{person.first_name} {person.last_name}"
            ),
            body=gettext(
                "Für {player} ({team}) wurde eine Änderung beantragt: {changes}. "
                "Bitte im Kader entscheiden."
            ).format(
                player=f"{person.first_name} {person.last_name}",
                team=playerlist.team.description,
                changes=summary,
            ),
        )

    @classmethod
    def pass_number_requested(cls, request_row, playerlist) -> NotificationRecord:
        """Backwards-compatible name for the pass-number/change request notice."""
        return cls.player_change_requested(request_row, playerlist)

    @staticmethod
    def team_recipient(team_id, team_name=None) -> str:
        """The team account's e-mail address, when one is configured."""
        from django.contrib.auth.models import User

        if team_name is None:
            from gamedays.models import Team

            team_name = (
                Team.objects.filter(pk=team_id).values_list("name", flat=True).first()
            )
        if not team_name:
            return ""
        return (
            User.objects.filter(username=team_name)
            .exclude(email="")
            .values_list("email", flat=True)
            .first()
            or ""
        )

    @classmethod
    def player_change_decided(
        cls, request_row, playerlist, actor, player=None
    ) -> NotificationRecord:
        """Tell the team account that the league decided its request."""
        person = (player or request_row.player).person
        recipient = ""
        team_description = ""
        if playerlist is not None:
            team = playerlist.team
            recipient = cls.team_recipient(playerlist.team_id, team_name=team.name)
            team_description = team.description
        approved = request_row.status == "approved"
        if request_row.requested_number:
            kind = "pass_number_decided"
        elif (
            request_row.requested_jersey_number is not None
            and not request_row.requests_markers
        ):
            kind = "jersey_number_decided"
        elif request_row.requests_markers:
            kind = "markers_decided"
        else:
            kind = "player_change_decided"
        outcome = gettext("genehmigt") if approved else gettext("abgelehnt")
        summary = cls._change_summary(request_row)
        return cls.backend.send(
            kind=kind,
            recipient=recipient,
            subject=gettext("Änderung {outcome}: {player}").format(
                outcome=outcome,
                player=f"{person.first_name} {person.last_name}",
            ),
            body=gettext(
                "Die Liga hat die Änderung für {player} ({team}) {outcome}: "
                "{changes}. Entscheidung durch {actor}."
            ).format(
                player=f"{person.first_name} {person.last_name}",
                team=team_description,
                outcome=outcome,
                changes=summary,
                actor=getattr(actor, "username", "") or "-",
            ),
        )
