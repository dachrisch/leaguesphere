from django.utils.translation import gettext as _
from rest_framework.fields import (
    SerializerMethodField,
    IntegerField,
    TimeField,
    BooleanField,
    CharField,
    DateField,
)
from rest_framework.serializers import Serializer

from gamedays.service.placeholder_service import GamedayPlaceholderService
from core.serializer_utils import ObfuscatorSerializer, ObfuscateField
from passcheck.service.eligibility_validation import (
    EligibilityValidator,
    ValidationError,
)


class RosterSerializer(ObfuscatorSerializer):
    JERSEY_NUMBER_C = "jersey_number"
    FIRST_NAME_C = "player__person__first_name"
    LAST_NAME_C = "player__person__last_name"
    PASS_NUMBER_C = "player__pass_number"
    FOREIGNER_MARKER_C = "player__foreigner_marker"
    HAS_YOUTH_PASS_C = "player__has_youth_pass"
    SEX_C = "player__person__sex"
    YEAR_OF_BIRTH_C = "player__person__year_of_birth"

    ALL_FIELD_VALUES = [
        "id",
        "player__id",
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
    ]
    jersey_number = SerializerMethodField()
    id = IntegerField()
    first_name = ObfuscateField(field_name=FIRST_NAME_C)
    last_name = ObfuscateField(field_name=LAST_NAME_C)
    pass_number = IntegerField(source=PASS_NUMBER_C)
    foreigner_marker = BooleanField(source=FOREIGNER_MARKER_C)
    has_youth_pass = BooleanField(source=HAS_YOUTH_PASS_C)
    sex = IntegerField(source=SEX_C)
    gamedays_counter = SerializerMethodField()
    isSelected = BooleanField(source="is_selected")
    joined_on = DateField(format="%d.%m.%Y")
    left_on = DateField(format="%d.%m.%Y")
    validationError = SerializerMethodField(
        required=False, method_name="get_validation_error"
    )
    isBanned = SerializerMethodField(required=False, method_name="get_is_banned")

    def get_validation_error(self, player: dict):
        """A ban is roster data and outranks every eligibility reason."""
        return self._ban_message(player)

    def get_is_banned(self, player: dict) -> bool:
        """A ban apart from the other validation errors.

        The UI locks only a ban: a max-gamedays, max-subs or max-strength
        error keeps the checker's double-click override, a ban must not.
        """
        return bool(self._ban_message(player))

    def _ban_message(self, player: dict):
        bans = self.context.get("bans") or {}
        return bans.get(player.get("player__id"))

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if data.get("validationError") is None:
            data.pop("validationError", None)
        if data.get("isBanned") is False:
            data.pop("isBanned", None)
        return data

    def get_jersey_number(self, obj: dict):
        gameday_jersey = obj["gameday_jersey"]
        if gameday_jersey is not None:
            return gameday_jersey
        return obj[self.JERSEY_NUMBER_C]

    def get_gamedays_counter(self, obj: dict):
        all_leagues = self.context.get("all_leagues", [])
        gamedays_counters = {}
        for league in all_leagues:
            field_name = f'{league["gamedays__league"]}'
            gamedays_counters[field_name] = obj[field_name]
        return gamedays_counters


class SidelineSerializer(ObfuscatorSerializer):
    """One sideline entry (Trainer, Physio, ...) on a gameday.

    Carries no jersey, no strength and no eligibility: only presence and the
    ban message (a ban covers every roster entry, sideline included).
    """

    id = IntegerField()
    first_name = ObfuscateField(field_name=RosterSerializer.FIRST_NAME_C)
    last_name = ObfuscateField(field_name=RosterSerializer.LAST_NAME_C)
    pass_number = IntegerField(source=RosterSerializer.PASS_NUMBER_C)
    role = CharField(source="sideline_role__name")
    present = BooleanField(source="sideline_present")
    validationError = SerializerMethodField(
        required=False, method_name="get_validation_error"
    )
    isBanned = SerializerMethodField(required=False, method_name="get_is_banned")

    def _ban_message(self, entry: dict):
        bans = self.context.get("bans") or {}
        return bans.get(entry.get("player__id"))

    def get_validation_error(self, entry: dict):
        return self._ban_message(entry)

    def get_is_banned(self, entry: dict) -> bool:
        return bool(self._ban_message(entry))

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if data.get("validationError") is None:
            data.pop("validationError", None)
        if data.get("isBanned") is False:
            data.pop("isBanned", None)
        return data


class RosterValidationSerializer(RosterSerializer):
    def get_validation_error(self, player: dict):
        # Before the validator, so before its exemption path too: a ban is
        # not an eligibility rule a youth/female exemption may skip.
        ban = self._ban_message(player)
        if ban:
            return ban
        validator: EligibilityValidator = self.context.get("validator")
        if not validator:
            return _("passcheck.serializer.missing_validator")
        try:
            validator.validate(player)
        except ValidationError as exception:
            return str(exception)
        return None

    def to_representation(self, instance):
        data = super().to_representation(instance)
        ignore_fields = ["sex", "gamedays_counter"]
        for field in ignore_fields:
            data.pop(field, None)
        return data


class PasscheckGamesListSerializer(Serializer):
    SCHEDULED_C = "scheduled"
    FIELD_C = "field"
    GAMEDAY_ID_C = "gameday_id"
    AWAY_ID_C = "away_id"
    AWAY_C = "away"
    HOME_ID_C = "home_id"
    HOME_C = "home"
    CHECKED_HOME = "is_checked_home"
    CHECKED_AWAY = "is_checked_away"
    PLACEHOLDER_HOME = "is_placeholder_home"
    PLACEHOLDER_AWAY = "is_placeholder_away"

    ALL_FIELD_VALUES = [
        "id",
        GAMEDAY_ID_C,
        FIELD_C,
        SCHEDULED_C,
        HOME_C,
        HOME_ID_C,
        AWAY_C,
        AWAY_ID_C,
        CHECKED_HOME,
        CHECKED_AWAY,
        PLACEHOLDER_HOME,
        PLACEHOLDER_AWAY,
    ]
    id = IntegerField(required=False)
    gameday_id = IntegerField()
    field = IntegerField()
    scheduled = TimeField()
    home = SerializerMethodField()
    away = SerializerMethodField()

    def get_home(self, obj: dict):
        name = obj[self.HOME_C]
        if name is None:
            game_id = obj.get("id")
            if game_id is not None:
                name = GamedayPlaceholderService.resolve_placeholder(
                    game_id, is_home=True
                )
            else:
                name = "TBD"
        return self._get_team_values(
            name,
            obj[self.HOME_ID_C],
            obj[self.CHECKED_HOME],
            obj[self.PLACEHOLDER_HOME],
        )

    def get_away(self, obj: dict):
        name = obj[self.AWAY_C]
        if name is None:
            game_id = obj.get("id")
            if game_id is not None:
                name = GamedayPlaceholderService.resolve_placeholder(
                    game_id, is_home=False
                )
            else:
                name = "TBD"
        return self._get_team_values(
            name,
            obj[self.AWAY_ID_C],
            obj[self.CHECKED_AWAY],
            obj[self.PLACEHOLDER_AWAY],
        )

    # noinspection PyMethodMayBeStatic
    def _get_team_values(self, name, team_id, is_checked, is_placeholder):
        return {
            "id": team_id,
            "name": name,
            "isChecked": is_checked,
            # nobody to check until the team is known
            "isCheckable": team_id is not None and not is_placeholder,
        }


class PlayerAllGamedaysSerializer(Serializer):
    id = IntegerField()
    name = CharField(source="gameday__name")
    date = SerializerMethodField(source="gameday__date")

    def get_date(self, obj: dict):
        return obj["gameday__date"].strftime("%d.%m.%Y")
