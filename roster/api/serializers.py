"""Serializers for roster's REST API.

The API is the object exchange next to ``core.roster_port``: the port answers
passcheck in process, the API answers the React app and anything outside this
process. Both read the same rows, so a test can compare them.
"""

from typing import Optional

from rest_framework.fields import (
    BooleanField,
    CharField,
    DateField,
    IntegerField,
    SerializerMethodField,
)
from rest_framework.serializers import Serializer


class GamedayRosterRowSerializer(Serializer):
    """One player available on a gameday, with the verification inputs."""

    id = IntegerField()
    first_name = CharField(source="player__person__first_name")
    last_name = CharField(source="player__person__last_name")
    pass_number = CharField(source="player__pass_number")
    sex = IntegerField(source="player__person__sex")
    year_of_birth = IntegerField(source="player__person__year_of_birth")
    jersey_number = SerializerMethodField()
    gameday_jersey = IntegerField(allow_null=True)
    is_selected = BooleanField()
    joined_on = DateField()
    left_on = DateField(allow_null=True)
    left_reason = CharField(allow_blank=True)
    sideline_role = IntegerField(allow_null=True)
    sideline_role_name = SerializerMethodField()
    sideline_present = BooleanField()

    def get_sideline_role_name(self, row) -> str:
        """The sideline role's label; empty for a player."""
        return row["sideline_role__name"] or ""

    def get_jersey_number(self, row) -> Optional[int]:
        """The jersey worn on this gameday, else the roster number."""
        return (
            row["gameday_jersey"]
            if row["gameday_jersey"] is not None
            else row["jersey_number"]
        )


class PlayerGamedaySerializer(Serializer):
    id = IntegerField()
    name = CharField()
    date = CharField()


class PlayerGamedayLeagueSerializer(Serializer):
    league_name = CharField()
    gamedays = PlayerGamedaySerializer(many=True)


class ActiveBanSerializer(Serializer):
    """One active ban of one player, as the ban query resolves it."""

    pk = IntegerField()
    player_id = IntegerField()
    ban_type = CharField()
    rule = CharField(allow_blank=True)
    reason = CharField(allow_blank=True)
    end = DateField(allow_null=True)
    first_eligible_gameday = DateField(allow_null=True)
    overridden = BooleanField()
    message = CharField()
