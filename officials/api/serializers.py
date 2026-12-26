import datetime
from collections import Counter, defaultdict

from django.db.models import Prefetch, QuerySet, Max
from django.utils.translation import gettext_lazy as _
from rest_framework.fields import (
    CharField,
    SerializerMethodField,
    BooleanField,
    DateField,
    IntegerField,
)
from rest_framework.serializers import ModelSerializer, Serializer

from gamedays.models import GameOfficial
from gamedays.service.draft_visibility import hide_drafts
from core.serializer_utils import Obfuscator
from officials.models import (
    Official,
    OfficialLicenseHistory,
    EmptyOfficialLicenseHistory,
    OfficialExternalGames,
)
from officials.service.boff_license_calculation import LicenseStrategy
from officials.service.moodle.moodle_service import MoodleService

SCORECARD_JUDGE = "Scorecard Judge"
PREFETCHED_LICENSE_HISTORY = "prefetched_license_history"
# The gamelist queryset computes the adjusted game count in SQL once per row;
# the alias keeps it distinct from OfficialExternalGames.calculated_number_games
# (a property that would otherwise issue one aggregate query per row).
ANNOTATED_CALCULATED_GAMES = "annotated_calculated_number_games"


def prefetch_official_license_history():
    """Prefetch the newest relevant license history of every official.

    ``OfficialSerializer`` needs the newest license three times per row
    (``license``, ``is_valid``, ``valid_until``). Prefetching keeps the whole
    list at a single extra query instead of three per official.
    """
    return Prefetch(
        "officiallicensehistory_set",
        queryset=OfficialLicenseHistory.objects.select_related("license")
        .exclude(license=LicenseStrategy.NO_LICENSE)
        .order_by_rank("-created_at__year"),
        to_attr=PREFETCHED_LICENSE_HISTORY,
    )


class OfficialExternalGamesSerializer(ModelSerializer):
    date = DateField(format="%d.%m.%Y")
    notification_date = DateField(format="%d.%m.%Y")
    calculated_number_games = SerializerMethodField("get_calculated_number_games")
    reporter_name = SerializerMethodField("get_reporter_name")
    association = CharField(source="association.abbr", read_only=True)

    class Meta:
        model = OfficialExternalGames
        exclude = ("official",)

    def __init__(self, is_staff=False, is_self=False, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.is_staff = is_staff
        self.is_self = is_self

    def get_reporter_name(self, obj: OfficialExternalGames):
        if self.is_staff or self.is_self:
            return obj.reporter_name
        return Obfuscator.obfuscate(*obj.reporter_name.split(" ")[:2])

    def get_calculated_number_games(self, obj: OfficialExternalGames):
        # The gamelist queryset annotates this once for all rows; a serializer
        # built from a single instance (no annotation) still works via the
        # model property.
        annotated = getattr(obj, ANNOTATED_CALCULATED_GAMES, None)
        if annotated is not None:
            return annotated
        return obj.calculated_number_games


class OfficialTeamListScorecardSerializer(Serializer):
    ALL_FIELD_VALUES = ["last_name", "first_name", "id", "team__description"]
    team = CharField(source="team__description")
    last_name = CharField()
    first_name = CharField()
    id = IntegerField()
    license = CharField(allow_null=True)
    # Ahead of today for a license that has not started yet (is_valid is false).
    valid_from = DateField(allow_null=True)
    valid_until = DateField(allow_null=True)
    is_valid = BooleanField()


class OfficialSerializer(ModelSerializer):
    team = CharField(source="team.description")
    association = SerializerMethodField()
    name = SerializerMethodField()
    last_name = SerializerMethodField()
    first_name = SerializerMethodField()
    is_valid = SerializerMethodField("check_license_validation")
    valid_until = SerializerMethodField()
    wants_to_whistle = SerializerMethodField()
    license = SerializerMethodField()
    email = SerializerMethodField()

    class Meta:
        model = Official
        exclude = ("external_id", "user")

    def __init__(self, is_staff=False, fetch_email=False, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.is_staff = is_staff
        self.fetch_email = fetch_email and is_staff
        self.emails_by_external_id = self._fetch_emails_by_external_id()
        self._license_history_by_official_id = {}

    def _fetch_emails_by_external_id(self) -> dict:
        """Resolve every e-mail with a handful of Moodle calls, not one per row."""
        if not self.fetch_email:
            return {}
        external_ids = [
            str(official.external_id)
            for official in self._iter_officials()
            if getattr(official, "external_id", None) not in (None, "")
        ]
        if not external_ids:
            return {}
        return MoodleService().get_user_emails_by_external_ids(external_ids)

    def _iter_officials(self):
        if self.instance is None:
            return []
        if isinstance(self.instance, Official):
            return [self.instance]
        return self.instance

    def get_last_name(self, obj: Official):
        return self._obfuscate_text_if_needed(obj.last_name)

    def get_first_name(self, obj: Official):
        return self._obfuscate_text_if_needed(obj.first_name)

    def _obfuscate_text_if_needed(self, text: str) -> str:
        if self.is_staff:
            return text
        return Obfuscator.obfuscate(text)

    def get_license(self, obj):
        license_history = self._get_license_history(obj)
        return license_history.license.name

    def get_email(self, obj: Official):
        if not self.fetch_email:
            return ""
        return self.emails_by_external_id.get(str(obj.external_id), "")

    # noinspection PyMethodMayBeStatic
    def get_association(self, obj):
        try:
            return obj.team.association.abbr
        except AttributeError:
            return _("officials.api.no_association")

    def check_license_validation(self, obj):
        newest_license = self._get_license_history(obj)
        date_is_valid = newest_license.valid_until() > datetime.date.today()
        has_valid_license = newest_license.license.pk != 4
        return date_is_valid and has_valid_license

    def get_name(self, obj):
        return Obfuscator.reveal_unless_obfuscated(
            self.is_staff, obj.first_name, obj.last_name
        )

    def get_valid_until(self, obj):
        newest_license = self._get_license_history(obj)
        return newest_license.valid_until()

    def get_wants_to_whistle(self, obj):
        return obj.association is not None

    # noinspection PyMethodMayBeStatic
    def _get_license_history(self, obj):
        cached_license_history = self._license_history_by_official_id.get(obj.pk)
        if cached_license_history is not None:
            return cached_license_history
        prefetched_license_history = getattr(obj, PREFETCHED_LICENSE_HISTORY, None)
        if prefetched_license_history is not None:
            newest_license = (
                prefetched_license_history[0] if prefetched_license_history else None
            )
        else:
            newest_license: OfficialLicenseHistory = (
                obj.officiallicensehistory_set.select_related("license")
                .exclude(license=LicenseStrategy.NO_LICENSE)
                .order_by_rank("-created_at__year")
                .first()
            )
        if newest_license is None:
            newest_license = EmptyOfficialLicenseHistory()
        self._license_history_by_official_id[obj.pk] = newest_license
        return newest_license


class OfficialGameCountSerializer(OfficialSerializer):
    position_count = SerializerMethodField()

    def __init__(self, season, is_staff=False, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.is_staff = is_staff
        self.season = season

    def get_position_count(self, obj: Official):
        """The official's games of the season per position.

        Counted from the prefetched relations (see ``OfficialService``): a
        query per position and row made the public page grow with the team.
        """
        external = defaultdict(int)
        for entry in obj.officialexternalgames_set.all():
            if entry.date.year == self.season:
                annotated = getattr(entry, ANNOTATED_CALCULATED_GAMES, None)
                external[entry.position] += (
                    entry.calculated_number_games if annotated is None else annotated
                )
        internal = Counter(
            game.position
            for game in obj.gameofficial_set.all()
            if game.gameinfo.gameday.date.year == self.season
        )
        referee_ext = external["Referee"]
        down_judge_ext = external["Down Judge"]
        field_judge_ext = external["Field Judge"]
        side_judge_ext = external["Side Judge"]
        overall_ext = (
            referee_ext
            + down_judge_ext
            + field_judge_ext
            + side_judge_ext
            + external["Mix"]
        )
        overall = sum(
            count for position, count in internal.items() if position != SCORECARD_JUDGE
        )
        referee = internal["Referee"]
        down_judge = internal["Down Judge"]
        field_judge = internal["Field Judge"]
        side_judge = internal["Side Judge"]
        return {
            "scorecard": {
                "referee": referee,
                "down_judge": down_judge,
                "field_judge": field_judge,
                "side_judge": side_judge,
                "overall": overall,
            },
            "external": {
                "referee": referee_ext,
                "down_judge": down_judge_ext,
                "field_judge": field_judge_ext,
                "side_judge": side_judge_ext,
                "overall": overall_ext,
            },
            "sum": {
                "overall": overall_ext + overall,
                "referee": referee + referee_ext,
                "down_judge": down_judge + down_judge_ext,
                "field_judge": field_judge + field_judge_ext,
                "side_judge": side_judge + side_judge_ext,
            },
        }


class OfficialGamelistSerializer(OfficialSerializer):
    is_valid = BooleanField(default=True)
    dffl_games = SerializerMethodField("get_dffl_games")
    external_games = SerializerMethodField("get_external_games")

    def __init__(
        self, season, is_staff=False, is_self=False, viewer=None, *args, **kwargs
    ):
        super().__init__(*args, **kwargs)
        self.is_staff = is_staff
        self.is_self = is_self
        self.season = season
        # who reads the page: decides which draft gamedays are listed
        self.viewer = viewer

    def _obfuscate_text_if_needed(self, text: str) -> str:
        # The Moodle-logged-in official sees their own unobfuscated data,
        # without gaining any of staff's other privileges.
        if self.is_staff or self.is_self:
            return text
        return Obfuscator.obfuscate(text)

    def get_name(self, obj: Official):
        return Obfuscator.reveal_unless_obfuscated(
            self.is_staff or self.is_self, obj.first_name, obj.last_name
        )

    def get_external_games(self, obj: Official):
        all_official_entries: QuerySet[OfficialExternalGames] = (
            obj.officialexternalgames_set.filter(date__year=self.season)
            # association.abbr is read by OfficialExternalGamesSerializer;
            # fetching it per row used to be free when association was a local
            # CharField, and is now an N+1 without this join.
            .select_related("association").annotate(
                **{
                    ANNOTATED_CALCULATED_GAMES: OfficialExternalGames.calculated_games_expression()
                }
            )
        )
        return {
            "all_games": OfficialExternalGamesSerializer(
                instance=all_official_entries,
                many=True,
                is_staff=self.is_staff,
                is_self=self.is_self,
            ).data,
            "number_games": sum(
                getattr(entry, ANNOTATED_CALCULATED_GAMES)
                for entry in all_official_entries
            ),
            "last_update": OfficialExternalGames.objects.all().aggregate(
                Max("notification_date")
            )["notification_date__max"],
        }

    def get_dffl_games(self, obj: Official):
        all_official_entries: QuerySet[GameOfficial] = (
            hide_drafts(
                obj.gameofficial_set.filter(gameinfo__gameday__date__year=self.season),
                self.viewer,
                "gameinfo__gameday__",
            )
            .exclude(position=SCORECARD_JUDGE)
            .select_related("gameinfo__gameday")
            .prefetch_related("gameinfo__gameresult_set__team")
        )
        all_games = []
        for current_official_entry in all_official_entries:
            all_games += [self._get_dffl_game_infos(current_official_entry)]
        return {"all_games": all_games, "number_games": len(all_games)}

    # noinspection PyMethodMayBeStatic
    def _get_dffl_game_infos(self, obj: GameOfficial):
        # a bracket game may not have its teams yet
        teams = {
            result.isHome: result.team.description
            for result in obj.gameinfo.gameresult_set.all()
            if result.team is not None
        }
        return {
            "position": obj.position,
            "game_official_id": obj.pk,
            "gameinfo_id": obj.gameinfo.pk,
            "gameday_id": obj.gameinfo.gameday_id,
            "gameday": obj.gameinfo.gameday.name,
            "date": obj.gameinfo.gameday.date.strftime("%d.%m.%Y"),
            "vs": f"{teams.get(True, '-')} vs {teams.get(False, '-')}",
            "standing": obj.gameinfo.standing,
        }


class GameOfficialAllInfoSerializer(Serializer):
    ID_C = "id"
    HOME_C = "home"
    AWAY_C = "away"
    NAME_C = "name"
    POSITION_C = "position"
    GAMEINFO_ID_C = "gameinfo_id"
    GAMEINFO_STANDING_C = "gameinfo__standing"
    GAMEDAY_ID_C = "gameinfo__gameday_id"
    GAMEDAY_NAME_C = "gameinfo__gameday__name"
    GAMEDAY_DATE_C = "gameinfo__gameday__date"
    GAMEINFO_OFFICIALS_ID_C = "gameinfo__officials_id"
    GAMEINFO_OFFICIALS_TEAM_DESCRIPTION_C = "gameinfo__officials__description"
    GAMEINFO_OFFICIALS_TEAM_NAME_C = "gameinfo__officials__name"
    OFFICIAL_FIRST_NAME_C = "official__first_name"
    OFFICIAL_LAST_NAME_C = "official__last_name"
    OFFICIAL_TEAM_NAME_C = "official__team__name"
    OFFICIAL_ID_C = "official_id"
    ALL_VALUE_FIELDS = [
        ID_C,
        HOME_C,
        AWAY_C,
        NAME_C,
        POSITION_C,
        GAMEINFO_ID_C,
        GAMEINFO_STANDING_C,
        GAMEDAY_ID_C,
        GAMEDAY_DATE_C,
        GAMEDAY_NAME_C,
        GAMEINFO_OFFICIALS_ID_C,
        GAMEINFO_OFFICIALS_TEAM_DESCRIPTION_C,
        GAMEINFO_OFFICIALS_TEAM_NAME_C,
        OFFICIAL_FIRST_NAME_C,
        OFFICIAL_LAST_NAME_C,
        OFFICIAL_TEAM_NAME_C,
        OFFICIAL_ID_C,
    ]

    name = SerializerMethodField("obfuscate_name")
    id = CharField()
    official_id = CharField(allow_null=True)
    gameday_name = CharField(source=GAMEDAY_NAME_C)
    gameday_date = SerializerMethodField()
    gameinfo_id = CharField()
    # Optional so manually built dicts (serializer unit tests) keep their old
    # wire shape; real list rows always carry the id from ALL_VALUE_FIELDS.
    gameday_id = CharField(source=GAMEDAY_ID_C, required=False)
    home = CharField()
    away = CharField()
    position = CharField()
    team_official_id = CharField(source=GAMEINFO_OFFICIALS_ID_C)
    team_name = CharField(source=GAMEINFO_OFFICIALS_TEAM_DESCRIPTION_C)
    standing = CharField(source=GAMEINFO_STANDING_C)
    official_first_name = CharField(source=OFFICIAL_FIRST_NAME_C)
    official_last_name = CharField(source=OFFICIAL_LAST_NAME_C)
    official_team_name = CharField(source=OFFICIAL_TEAM_NAME_C)

    def __init__(
        self,
        display_names_for_team=None,
        is_staff=False,
        *args,
        revealed=None,
        **kwargs,
    ):
        """``revealed`` maps a row id to whether its name shows (the list's
        role-driven masking, R3-7); without it the legacy rule decides."""
        super().__init__(*args, **kwargs)
        self.display_names_for_team = display_names_for_team
        self.is_staff = is_staff
        self.revealed = revealed

    def get_gameday_date(self, obj):
        return obj[self.GAMEDAY_DATE_C].strftime("%d.%m.%Y")

    def obfuscate_name(self, obj: dict):
        official_name = self._get_official_name(obj)
        if self._reveals(obj):
            name = official_name["name"]
        else:
            # A row can carry neither an official nor a typed name (the
            # scorecard leaves such rows behind). Splitting None used to 500
            # the whole list for every non-staff visitor.
            typed_name = official_name[self.NAME_C] or ""
            name = (
                Obfuscator.obfuscate(*typed_name.split(" ")[:2]) if typed_name else ""
            )
        if official_name["is_mapped"]:
            return name
        return f"{name} ?".strip()

    def _reveals(self, obj: dict) -> bool:
        if self.revealed is not None:
            return self.revealed[obj[self.ID_C]]
        return (
            self.display_names_for_team == obj[self.GAMEINFO_OFFICIALS_TEAM_NAME_C]
            or self.display_names_for_team == obj[self.OFFICIAL_TEAM_NAME_C]
            or self.is_staff
        )

    def _get_official_name(self, game_official: dict) -> dict:
        if game_official.get(self.OFFICIAL_FIRST_NAME_C) is not None:
            return {
                "is_mapped": True,
                "name": f"{game_official[self.OFFICIAL_FIRST_NAME_C]} {game_official[self.OFFICIAL_LAST_NAME_C]}",
            }
        return {"is_mapped": False, "name": game_official.get(self.NAME_C)}


class CrewPositionScorecardSerializer(Serializer):
    """One crew slot for the scorecard's preparation screen.

    `position` is the exact wire value the screen writes back into
    `GameOfficial.position`; `label` is what the operator sees. A configured
    league and the built-in defaults answer the same shape.
    """

    position = CharField()
    label = CharField()
    order = IntegerField()
    required = BooleanField()
