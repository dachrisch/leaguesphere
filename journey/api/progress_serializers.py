from rest_framework import serializers
from gamedays.models import Gameday, Gameinfo, Gameresult
from gamedays.service.fan_display import resolve_fan_displays
from gamedays.service.utils import utc_time_as_iso


class GameResultProgressSerializer(serializers.ModelSerializer):
    """Serializes game result (score) for game progress dashboard."""

    class Meta:
        model = Gameresult
        fields = ["fh", "sh", "pa"]
        read_only_fields = ["fh", "sh", "pa"]


class GameinfoProgressSerializer(serializers.ModelSerializer):
    """Serializes individual game within a gameday."""

    gameresult = serializers.SerializerMethodField()
    home_display = serializers.SerializerMethodField()
    away_display = serializers.SerializerMethodField()

    class Meta:
        model = Gameinfo
        fields = [
            "id",
            "field",
            "scheduled",
            "status",
            "gameStarted",
            "gameFinished",
            "gameresult",
            "home_display",
            "away_display",
        ]
        read_only_fields = fields

    def to_representation(self, instance):
        data = super().to_representation(instance)
        # gameStarted/gameFinished are stored UTC wall-clock times; emit them
        # as self-describing UTC ISO-8601 timestamps. `scheduled` stays the
        # human-entered local wall-clock time and is left untouched.
        for field in ("gameStarted", "gameFinished"):
            value = getattr(instance, field, None)
            if value is not None:
                data[field] = utc_time_as_iso(value)
        return data

    def get_gameresult(self, obj) -> dict | None:
        """Return the home team gameresult if it exists."""
        for result in obj.gameresult_set.all():
            if result.isHome:
                return GameResultProgressSerializer(result).data
        return None

    def _team_result(self, obj, is_home: bool):
        for result in obj.gameresult_set.all():
            if bool(result.isHome) is is_home:
                return result
        return None

    def _display_names(self, obj):
        home = self._team_result(obj, True)
        away = self._team_result(obj, False)
        results = (home, away)
        displays = resolve_fan_displays(
            [
                result.team
                for result in results
                if getattr(result, "team", None) is not None
            ]
        )
        return tuple(
            (
                None
                if getattr(result, "team", None) is None
                else displays[result.team.pk].full_name
            )
            for result in results
        )

    def _display_name(self, obj, is_home: bool):
        home, away = self._display_names(obj)
        return home if is_home else away

    def get_home_display(self, obj) -> str | None:
        return self._display_name(obj, True)

    def get_away_display(self, obj) -> str | None:
        return self._display_name(obj, False)


class GamedayProgressSerializer(serializers.ModelSerializer):
    """
    Serializes gameday with all games denormalized for progress dashboard.
    Aggregates hierarchical data (Gameday → Gameinfos → Gameresults)
    into a flat structure suitable for real-time progress tracking.
    """

    games = GameinfoProgressSerializer(
        source="gameinfo_set",
        many=True,
        read_only=True,
    )
    league_display = serializers.CharField(source="league.name", read_only=True)
    season_display = serializers.CharField(source="season.name", read_only=True)
    computed_status = serializers.SerializerMethodField()

    class Meta:
        model = Gameday
        fields = [
            "id",
            "name",
            "date",
            "start",
            "status",
            "league",
            "league_display",
            "season",
            "season_display",
            "games",
            "computed_status",
        ]
        read_only_fields = fields

    def get_computed_status(self, obj) -> str | None:
        """Compute status from games when Gameday.status is empty."""
        gameday_has_status = obj.status is not None and obj.status != ""
        if gameday_has_status:
            return None

        games_list = list(obj.gameinfo_set.all())
        if not games_list:
            return "PUBLISHED"

        all_completed = all(
            game.status == Gameinfo.STATUS_COMPLETED for game in games_list
        )
        return "COMPLETED" if all_completed else "PUBLISHED"
