"""Roster row serialization for the management pages and roster's REST API.

Moved out of ``passcheck`` in Phase R2: the roster page renders roster's rows, so
it must not import the verification app's serializer. The verification API keeps
its own copy -- the two are separate layers now, and only the *output* shape the
React app consumes is shared by intent, not by import.
"""

from rest_framework.fields import (
    BooleanField,
    DateField,
    IntegerField,
    SerializerMethodField,
)

from core.serializer_utils import ObfuscateField, ObfuscatorSerializer
from roster.models import LEFT_REASON_CHOICES

JERSEY_NUMBER_C = "jersey_number"
FIRST_NAME_C = "player__person__first_name"
LAST_NAME_C = "player__person__last_name"
PASS_NUMBER_C = "player__pass_number"
FOREIGNER_MARKER_C = "player__foreigner_marker"
HAS_YOUTH_PASS_C = "player__has_youth_pass"
SEX_C = "player__person__sex"
YEAR_OF_BIRTH_C = "player__person__year_of_birth"

# The values a row must read to render a roster entry.
ROW_FIELDS = [
    "id",
    JERSEY_NUMBER_C,
    "gameday_jersey",
    FIRST_NAME_C,
    LAST_NAME_C,
    PASS_NUMBER_C,
    FOREIGNER_MARKER_C,
    HAS_YOUTH_PASS_C,
    SEX_C,
    YEAR_OF_BIRTH_C,
    "is_selected",
    "joined_on",
    "left_on",
    "left_reason",
    "sideline_role",
    "sideline_role__name",
]


class RosterRowSerializer(ObfuscatorSerializer):
    """One roster row: identity, jersey, participation and leave information."""

    jersey_number = SerializerMethodField()
    id = IntegerField()
    first_name = ObfuscateField(field_name=FIRST_NAME_C)
    last_name = ObfuscateField(field_name=LAST_NAME_C)
    pass_number = IntegerField(source=PASS_NUMBER_C)
    foreigner_marker = BooleanField(source=FOREIGNER_MARKER_C)
    has_youth_pass = BooleanField(source=HAS_YOUTH_PASS_C)
    has_pending_change = SerializerMethodField()
    has_approved_transfer = SerializerMethodField()
    player_id = SerializerMethodField()
    sex = IntegerField(source=SEX_C)
    gamedays_counter = SerializerMethodField()
    isSelected = BooleanField(source="is_selected")
    joined_on = DateField(format="%d.%m.%Y")
    left_on = DateField(format="%d.%m.%Y")
    left_reason = SerializerMethodField()
    left_reason_display = SerializerMethodField()
    sideline_role = IntegerField(allow_null=True)
    sideline_role_name = SerializerMethodField()

    def get_jersey_number(self, obj: dict):
        gameday_jersey = obj["gameday_jersey"]
        if gameday_jersey is not None:
            return gameday_jersey
        return obj[JERSEY_NUMBER_C]

    def get_gamedays_counter(self, obj: dict):
        all_leagues = self.context.get("all_leagues", [])
        return {
            f'{league["gamedays__league"]}': obj[f'{league["gamedays__league"]}']
            for league in all_leagues
        }

    def get_left_reason(self, obj: dict):
        return obj.get("left_reason") or ""

    def get_left_reason_display(self, obj: dict):
        return dict(LEFT_REASON_CHOICES).get(obj.get("left_reason"), "")

    def get_sideline_role_name(self, obj: dict):
        """The sideline role's label; empty for a player."""
        return obj.get("sideline_role__name") or ""

    def get_has_pending_change(self, obj: dict) -> bool:
        return bool(obj.get("has_pending_change", False))

    def get_has_approved_transfer(self, obj: dict) -> bool:
        return bool(obj.get("has_approved_transfer", False))

    def get_player_id(self, obj: dict):
        """The person id the player page is keyed on (``None`` if not read)."""
        return obj.get("player_id")
