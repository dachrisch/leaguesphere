import logging

from django.db import transaction
from rest_framework.fields import (
    CharField,
    DateField,
    SerializerMethodField,
    IntegerField,
)
from rest_framework.serializers import ModelSerializer, Serializer
from drf_spectacular.utils import extend_schema_field

from gamedays.models import (
    Gameday,
    GamedayDesignerState,
    Gameinfo,
    GameOfficial,
    GameSetup,
    Season,
    League,
    Gameresult,
    ResourceUrl,
    Team,
)
from gamedays.service.gamelog import gameday_ref_now, scoring_entry_key
from gamedays.service.placeholder_service import GamedayPlaceholderService
from gamedays.service.team_name_history import former_name_entries
from gamedays.service.utils import utc_time_as_iso

logger = logging.getLogger(__name__)


class SeasonSerializer(ModelSerializer):
    class Meta:
        model = Season
        fields = ["id", "name"]


class LeagueSerializer(ModelSerializer):
    season_ids = SerializerMethodField()

    class Meta:
        model = League
        fields = ["id", "name", "slug", "season_ids"]

    def get_season_ids(self, league) -> list[int]:
        """The seasons this league has a team assignment for."""
        return [entry.season_id for entry in league.seasonleagueteam_set.all()]


class TeamFormerNameSerializer(Serializer):
    description = CharField()
    name = CharField()
    display_name = CharField()
    valid_from = DateField(allow_null=True)
    valid_until = DateField()


class TeamSerializer(ModelSerializer):
    """Public team directory entry for the embeddable widget/generator.

    Only non-personal display fields: the widget needs a stable id, the full
    name, the short abbreviation used in results, and the optional logo. The
    club fields are additive: ``club_name``/``category_label`` let a
    fan-facing surface show the club plus a badge, while ``description`` stays
    the full, unique team name management surfaces rely on. ``former_names``
    is the additive historical-name list (#3266).
    """

    club_name = CharField(read_only=True)
    category_label = CharField(source="category_badge", read_only=True)
    fan_name = CharField(source="fan_display_name", read_only=True)
    former_names = SerializerMethodField()

    class Meta:
        model = Team
        fields = [
            "id",
            "name",
            "description",
            "logo",
            "club",
            "club_name",
            "category",
            "category_label",
            "fan_name",
            "former_names",
        ]

    @extend_schema_field(TeamFormerNameSerializer(many=True))
    def get_former_names(self, obj) -> list[dict]:
        return former_name_entries(obj)


class ResourceUrlSerializer(ModelSerializer):
    id = IntegerField(required=False)

    class Meta:
        model = ResourceUrl
        fields = ["id", "url", "description"]


class GamedaySerializer(ModelSerializer):
    resource_urls = ResourceUrlSerializer(
        many=True, source="resourceurl_set", required=False
    )
    # The mobile clients need the league name, not just the pk; the field is
    # read-only so the existing write payload stays unchanged.
    league_display = CharField(source="league.name", read_only=True)

    class Meta:
        model = Gameday
        fields = "__all__"
        read_only_fields = ["author"]
        extra_kwargs = {"start": {"format": "%H:%M"}}

    def update(self, instance, validated_data):
        resource_urls = validated_data.pop("resourceurl_set", None)
        with transaction.atomic():
            gameday = super().update(instance, validated_data)
            if resource_urls is not None:
                self._sync_resource_urls(gameday, resource_urls)
        return gameday

    @staticmethod
    def _sync_resource_urls(gameday, resource_urls):
        existing = {ru.id: ru for ru in gameday.resourceurl_set.all()}
        seen_ids = set()
        for item in resource_urls:
            ru_id = item.get("id")
            if ru_id and ru_id in existing:
                ru = existing[ru_id]
                ru.url = item["url"]
                ru.description = item["description"]
                ru.save()
                seen_ids.add(ru_id)
            else:
                ResourceUrl.objects.create(
                    gameday=gameday,
                    url=item["url"],
                    description=item["description"],
                )
        for ru_id, ru in existing.items():
            if ru_id not in seen_ids:
                ru.delete()


class GamedayListSerializer(ModelSerializer):
    season_display = SerializerMethodField()
    league_display = SerializerMethodField()
    has_designer_state = SerializerMethodField()

    class Meta:
        model = Gameday
        fields = [
            "id",
            "name",
            "season",
            "season_display",
            "league",
            "league_display",
            "date",
            "start",
            "format",
            "author",
            "address",
            "status",
            "has_designer_state",
        ]
        read_only_fields = ["author"]
        extra_kwargs = {"start": {"format": "%H:%M"}}

    def get_season_display(self, obj) -> str:
        return (
            obj.season.name if obj.season else ""
        )  # pragma: no branch -- season FK is non-nullable

    def get_league_display(self, obj) -> str:
        return (
            obj.league.name if obj.league else ""
        )  # pragma: no branch -- league FK is non-nullable

    def get_has_designer_state(self, obj) -> bool:
        try:
            return obj.designer_state is not None
        except GamedayDesignerState.DoesNotExist:
            return False


class GamedayInfoSerializer(Serializer):
    id = IntegerField()
    name = SerializerMethodField()

    def get_name(self, obj: dict):
        return f"{obj['name']} ({obj['league__name']})"


class GameOfficialSerializer(ModelSerializer):
    class Meta:
        model = GameOfficial
        exclude = ("gameinfo",)


class GameinfoSerializer(ModelSerializer):
    halftime_score = SerializerMethodField()
    final_score = SerializerMethodField()

    class Meta:
        model = Gameinfo
        fields = [
            "status",
            "gameStarted",
            "gameHalftime",
            "gameFinished",
            "halftime_score",
            "final_score",
        ]

    def to_representation(self, instance):
        data = super().to_representation(instance)
        # The stored TimeField values are raw UTC wall-clock times; recombine
        # them into self-describing UTC ISO-8601 timestamps so the mutation
        # endpoint responses (game start/halftime/finish) render in the
        # viewer's local time instead of showing the raw UTC clock.
        for field in ("gameStarted", "gameHalftime", "gameFinished"):
            value = getattr(instance, field, None)
            if value is not None:
                data[field] = utc_time_as_iso(value)
        return data

    def _get_scores(self, obj):
        results = obj.gameresult_set.all()
        scores = {"home_fh": 0, "home_sh": 0, "away_fh": 0, "away_sh": 0}
        for r in results:
            prefix = "home" if r.isHome else "away"
            scores[f"{prefix}_fh"] = r.fh or 0
            scores[f"{prefix}_sh"] = r.sh or 0
        return scores

    def get_halftime_score(self, obj) -> dict:
        scores = self._get_scores(obj)
        return {"home": scores["home_fh"], "away": scores["away_fh"]}

    def get_final_score(self, obj) -> dict:
        scores = self._get_scores(obj)
        return {
            "home": scores["home_fh"] + scores["home_sh"],
            "away": scores["away_fh"] + scores["away_sh"],
        }


class GameSetupSerializer(ModelSerializer):
    class Meta:
        model = GameSetup
        fields = [
            "ctResult",
            "direction",
            "fhPossession",
            "qbHome",
            "qbAway",
            "device_id",
        ]
        # v1 submits its untouched form fields as empty strings (or omits an
        # undefined coin toss). The game still has to start — only a truly
        # invalid value (wrong type, over max_length) may reject the request.
        extra_kwargs = {
            **{
                field: {"required": False, "allow_blank": True}
                for field in ("ctResult", "direction", "fhPossession")
            },
            # The quarterbacks are optional typing aids; `null`/omitted means
            # "not chosen".
            **{
                field: {
                    "required": False,
                    "allow_null": True,
                }
                for field in ("qbHome", "qbAway")
            },
            # The per-game device lock is write-only: the endpoints that need
            # to read it already answer with it on a 409, and keeping it out of
            # the GET/PUT body leaves the old app's setup contract unchanged.
            # ``allow_null``: a client that has no device id yet sends null
            # (a plain JSON field default); that must not 400 -- it is mapped
            # to the empty value, never to a lock release.
            "device_id": {
                "required": False,
                "allow_blank": True,
                "allow_null": True,
                "write_only": True,
            },
        }


class GameFinalizer(ModelSerializer):
    class Meta:
        model = GameSetup
        fields = ["homeCaptain", "awayCaptain", "hasFinalScoreChanged", "note"]


class GameLogSerializer(Serializer):
    ID = "id"
    GAME_HALFTIME = "gameHalftime"
    HOME_TEAM = "home"
    AWAY_TEAM = "away"
    SCORE_HOME_SH = "score_home_sh"
    SCORE_HOME_FH = "score_home_fh"
    SCORE_HOME_OVERALL = "score_home_overall"
    SCORE_AWAY_OVERALL = "score_away_overall"
    SCORE_AWAY_FH = "score_away_fh"
    SCORE_AWAY_SH = "score_away_sh"
    TEAMLOG_HOME = "teamlog_home"
    TEAMLOG_AWAY = "teamlog_away"
    GAMEDAY_DATE = "gameday_date"
    IN_POSSESSION = "inPossession"
    EVENTS = "events"

    ALL_FIELD_VALUES = [
        ID,
        GAME_HALFTIME,
        HOME_TEAM,
        AWAY_TEAM,
        SCORE_HOME_OVERALL,
        SCORE_HOME_FH,
        SCORE_HOME_SH,
        SCORE_AWAY_OVERALL,
        SCORE_AWAY_FH,
        SCORE_AWAY_SH,
        IN_POSSESSION,
    ]

    gameId = IntegerField(source=ID)
    isFirstHalf = SerializerMethodField("check_first_half")
    inPossession = CharField(allow_null=True)
    events = SerializerMethodField()
    home = SerializerMethodField()
    away = SerializerMethodField()

    def get_events(self, obj: dict) -> list:
        return obj.get(self.EVENTS, [])

    def check_first_half(self, obj: dict) -> bool:
        return obj[self.GAME_HALFTIME] is None

    def get_home(self, obj: dict) -> dict:
        return self._get_team(is_home=True, obj=obj)

    def get_away(self, obj: dict) -> dict:
        return self._get_team(is_home=False, obj=obj)

    def _get_team(self, obj: dict, is_home: bool) -> dict:
        score_key = self.SCORE_HOME_OVERALL if is_home else self.SCORE_AWAY_OVERALL
        fh_key = self.SCORE_HOME_FH if is_home else self.SCORE_AWAY_FH
        sh_key = self.SCORE_HOME_SH if is_home else self.SCORE_AWAY_SH
        entries_firsthalf, entries_secondhalf = self._get_entries(
            is_home=is_home, obj=obj
        )
        name = obj[self.HOME_TEAM] if is_home else obj[self.AWAY_TEAM]
        if name is None:
            name = GamedayPlaceholderService.resolve_placeholder(obj[self.ID], is_home)
        team_id = obj["home_id"] if is_home else obj["away_id"]
        return {
            "id": team_id,
            "name": name,
            "score": obj[score_key],
            "firsthalf": {"score": obj[fh_key], "entries": entries_firsthalf},
            "secondhalf": {"score": obj[sh_key], "entries": entries_secondhalf},
        }

    def _get_entries(self, is_home: bool, obj: dict):
        teamlog = self.TEAMLOG_HOME if is_home else self.TEAMLOG_AWAY
        teamlog = obj[teamlog]
        ref_now = self._gameday_ref_now(obj)
        teamlog_firsthalf = []
        teamlog_secondhalf = []
        for entry in teamlog:
            if entry["half"] == 1:
                teamlog_firsthalf += [entry]
            else:
                teamlog_secondhalf += [entry]
        teamlog_firsthalf = self._create_entries_for_half(teamlog_firsthalf, ref_now)
        teamlog_secondhalf = self._create_entries_for_half(teamlog_secondhalf, ref_now)
        return teamlog_firsthalf, teamlog_secondhalf

    @staticmethod
    def _gameday_ref_now(obj: dict):
        """Anchor log times to the gameday date, not to the request time."""
        return gameday_ref_now(obj.get(GameLogSerializer.GAMEDAY_DATE))

    def _create_entries_for_half(self, half_entries: list, ref_now=None):
        result = dict()
        sequence_times = dict()
        entry: dict
        for entry in half_entries:
            sequence = entry["sequence"]
            if result.get(sequence) is None:
                result[sequence] = {"sequence": sequence}
            if entry["cop"]:
                result[entry["sequence"]].update(
                    {
                        "cop": entry["cop"],
                        "name": entry["event"],
                        "player": entry["player"],
                    }
                )
            else:
                key = scoring_entry_key(entry["event"])
                result[entry["sequence"]].update({key: entry["player"]})
            if entry["isDeleted"]:
                result[entry["sequence"]].update({"isDeleted": True})
            created_time = entry.get("created_time")
            if created_time is not None and (
                sequence not in sequence_times
                or created_time < sequence_times[sequence]
            ):
                # A touchdown and its conversion share one sequence: keep the
                # earliest submit time as the single time of that play. Add
                # `time` last so consumers that read the second key as the
                # event (scorecard) keep working.
                sequence_times[sequence] = created_time
                result[sequence]["time"] = utc_time_as_iso(
                    created_time, ref_now=ref_now
                )
        return list(result.values())
