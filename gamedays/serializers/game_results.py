from rest_framework import serializers
from gamedays.models import Gameresult, Gameinfo
from gamedays.service.placeholder_service import GamedayPlaceholderService
from gamedays.service.team_name_history import (
    history_by_team_ids,
    team_short_name_as_of,
    team_short_name_as_of_rows,
)


class GameResultSerializer(serializers.ModelSerializer):
    team_name = serializers.SerializerMethodField()

    class Meta:
        model = Gameresult
        fields = ["id", "team_id", "team_name", "fh", "sh", "pa", "isHome"]
        # the model default would hide a missing side; the update needs it
        extra_kwargs = {"isHome": {"required": True}}

    def get_team_name(self, obj) -> str:
        if obj.team:
            on_date = self.context.get("gameday_date")
            if on_date is None:
                gameinfo = getattr(obj, "gameinfo", None)
                gameday = getattr(gameinfo, "gameday", None) if gameinfo else None
                on_date = getattr(gameday, "date", None)
            if (
                on_date is not None
                and getattr(obj.team, "pk", None) is not None
                and hasattr(obj.team, "name_history")
            ):
                histories = self.context.get("name_histories")
                if histories is not None:
                    return team_short_name_as_of_rows(
                        obj.team.name, histories.get(obj.team.pk, []), on_date
                    )
                return team_short_name_as_of(obj.team, on_date)
            return obj.team.name

        return GamedayPlaceholderService.resolve_placeholder(
            obj.gameinfo_id, obj.isHome
        )


class GameResultsUpdateSerializer(serializers.Serializer):
    results = GameResultSerializer(many=True)

    def update(self, instance, validated_data):
        results_data = validated_data.get("results", [])

        home_fh = 0
        home_sh = 0
        away_fh = 0
        away_sh = 0

        for result_data in results_data:
            try:
                result = Gameresult.objects.get(
                    gameinfo=instance, isHome=result_data["isHome"]
                )
                result.fh = result_data.get("fh", result.fh)
                result.sh = result_data.get("sh", result.sh)
                result.pa = result_data.get("pa", result.pa)
                result.save()

                if result.isHome:
                    home_fh = result.fh or 0
                    home_sh = result.sh or 0
                else:
                    away_fh = result.fh or 0
                    away_sh = result.sh or 0
            except Gameresult.DoesNotExist:
                pass

        # Update status
        instance.status = Gameinfo.STATUS_COMPLETED
        instance.save()

        return instance


class GameInfoSerializer(serializers.ModelSerializer):
    """Serializer for displaying game info with results"""

    results = serializers.SerializerMethodField()
    halftime_score = serializers.SerializerMethodField()
    final_score = serializers.SerializerMethodField()

    class Meta:
        model = Gameinfo
        fields = [
            "id",
            "gameday",
            "scheduled",
            "field",
            "officials",
            "stage",
            "standing",
            "status",
            "results",
            "halftime_score",
            "final_score",
        ]
        read_only_fields = [
            "id",
            "gameday",
            "results",
            "halftime_score",
            "final_score",
        ]

    def get_results(self, obj) -> list:
        """Get all results for this game"""
        results = list(obj.gameresult_set.all())
        context = {**self.context}
        if context.get("gameday_date") is None:
            gameday = getattr(obj, "gameday", None)
            date = getattr(gameday, "date", None)
            if date is not None:
                context["gameday_date"] = date
        if context.get("gameday_date") is not None and "name_histories" not in context:
            teams = [
                result.team
                for result in results
                if getattr(result, "team", None) is not None
                and getattr(result.team, "pk", None) is not None
                and hasattr(result.team, "name_history")
            ]
            needs = [
                team
                for team in teams
                if "name_history" not in getattr(team, "_prefetched_objects_cache", {})
            ]
            if needs:
                context["name_histories"] = history_by_team_ids(
                    [team.pk for team in needs]
                )
        return GameResultSerializer(results, many=True, context=context).data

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


class GameInfoListSerializer(GameInfoSerializer):
    """Game list row for the Designer: also carries the canvas node link."""

    class Meta(GameInfoSerializer.Meta):
        fields = GameInfoSerializer.Meta.fields + ["designer_node_id"]
        read_only_fields = GameInfoSerializer.Meta.read_only_fields + [
            "designer_node_id"
        ]
