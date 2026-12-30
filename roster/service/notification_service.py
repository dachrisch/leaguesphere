"""Roster notifications through the notification center.

Transfers and pass-number/change requests create in-app notifications for the
league staff and an email delivery for the league's staff address; decisions
resolve the open notification and tell the other side. ``NotificationRecord``
is no longer written (the table stays as history).
"""

from django.contrib.auth import get_user_model
from django.urls import reverse

from gamedays.models import SeasonLeagueTeam
from league_table.models import LeagueSeasonConfig
from notifications.service import notify, resolve

TRANSFER_SUBJECT = "playerlisttransfer:{}"
CHANGE_SUBJECT = "passnumberchangerequest:{}"


def _person_name(person) -> str:
    return f"{person.first_name} {person.last_name}".strip()


def _active_staff():
    return get_user_model().objects.filter(is_active=True, is_staff=True)


def _league_ids(team_id, season_id):
    if season_id is None:
        return []
    return list(
        SeasonLeagueTeam.objects.filter(teams=team_id, season_id=season_id)
        .values_list("league_id", flat=True)
        .distinct()
    )


def _season_admins(action, team_id, season_id):
    from core.authz import holders_of

    league_ids = _league_ids(team_id, season_id)
    if not league_ids:
        return []
    users = {}
    for league_id in league_ids:
        for user in holders_of(action, league=league_id, legacy=_active_staff):
            users[user.pk] = user
    return list(users.values())


class NotificationService:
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
    def recipient_for(transfer) -> str:
        """The receiving league's staff address for the transfer's season."""
        return NotificationService.recipient_for_season(
            transfer.new_team_id, transfer.season_id
        )

    @staticmethod
    def team_recipient(team_id, team_name=None) -> str:
        """The team account's e-mail address, when one is configured."""
        from gamedays.models import Team

        if team_name is None:
            team_name = (
                Team.objects.filter(pk=team_id).values_list("name", flat=True).first()
            )
        if not team_name:
            return ""
        return (
            get_user_model()
            .objects.filter(username=team_name)
            .exclude(email="")
            .values_list("email", flat=True)
            .first()
            or ""
        )

    @staticmethod
    def _team_account(team_id, team_name=None):
        from gamedays.models import Team

        if team_name is None:
            team_name = (
                Team.objects.filter(pk=team_id).values_list("name", flat=True).first()
            )
        if not team_name:
            return None
        return get_user_model().objects.filter(username=team_name).first()

    @classmethod
    def transfer_params(cls, transfer) -> dict:
        player = transfer.current_team.player.person
        return {
            "player": _person_name(player),
            "current_team": transfer.current_team.team.description,
            "new_team": transfer.new_team.description,
        }

    @classmethod
    def transfer_initiated(cls, transfer, actor=None):
        return notify(
            "roster.transfer_requested",
            users=_season_admins(
                "transfer.approve", transfer.new_team_id, transfer.season_id
            ),
            emails=[cls.recipient_for(transfer)],
            params=cls.transfer_params(transfer),
            url=reverse("roster-transfer-list"),
            subject=TRANSFER_SUBJECT.format(transfer.pk),
            actor=actor or transfer.initiated_by,
        )

    @classmethod
    def transfer_decided(cls, transfer, actor=None):
        resolve(TRANSFER_SUBJECT.format(transfer.pk))
        kind = (
            "roster.transfer_approved"
            if transfer.status == "approved"
            else "roster.transfer_rejected"
        )
        return notify(
            kind,
            emails=[cls.recipient_for(transfer)],
            params=cls.transfer_params(transfer),
            url=reverse("roster-transfer-list"),
            actor=actor or transfer.approved_by,
        )

    @classmethod
    def player_change_requested(cls, request_row, playerlist, actor=None):
        person = request_row.player.person
        return notify(
            "roster.change_requested",
            users=_season_admins(
                "roster.edit", playerlist.team_id, playerlist.season_id
            ),
            emails=[cls.recipient_for_season(playerlist.team_id, playerlist.season_id)],
            params={
                "player": _person_name(person),
                "team": playerlist.team.description,
            },
            url=reverse("roster-pass-number-list"),
            subject=CHANGE_SUBJECT.format(request_row.pk),
            actor=actor or request_row.requested_by,
        )

    @classmethod
    def pass_number_requested(cls, request_row, playerlist, actor=None):
        """Backwards-compatible name for the pass-number/change request notice."""
        return cls.player_change_requested(request_row, playerlist, actor=actor)

    @classmethod
    def player_change_decided(cls, request_row, playerlist, actor, player=None):
        resolve(CHANGE_SUBJECT.format(request_row.pk))
        person = (player or request_row.player).person
        team_description = playerlist.team.description if playerlist is not None else ""
        team_account = (
            cls._team_account(playerlist.team_id, team_name=playerlist.team.name)
            if playerlist is not None
            else None
        )
        kind = (
            "roster.change_approved"
            if request_row.status == "approved"
            else "roster.change_rejected"
        )
        return notify(
            kind,
            users=[team_account] if team_account is not None else [],
            params={"player": _person_name(person), "team": team_description},
            url=reverse("roster-pass-number-list"),
            actor=actor,
        )
