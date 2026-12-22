"""drf-spectacular response contract for the journey club-metrics endpoint."""

from rest_framework import serializers


class ClubOptionSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()
    display_name = serializers.CharField()
    slug = serializers.CharField()


class ClubMetricsWindowSerializer(serializers.Serializer):
    start = serializers.CharField()
    end = serializers.CharField()


class UpcomingVenueGamedaySerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()
    date = serializers.CharField()
    start = serializers.CharField()
    league = serializers.IntegerField()
    league_display = serializers.CharField()
    season = serializers.IntegerField()
    season_display = serializers.CharField()


class RefereeCoverageSerializer(serializers.Serializer):
    games = serializers.IntegerField()
    required_positions = serializers.IntegerField()
    assigned_positions = serializers.IntegerField()
    fully_covered_games = serializers.IntegerField()
    coverage_rate = serializers.FloatField()
    license_checked_games = serializers.IntegerField()
    license_compliant_games = serializers.IntegerField()


class ClubInWindowMetricsSerializer(serializers.Serializer):
    upcoming_gamedays = UpcomingVenueGamedaySerializer(many=True)
    live_games = serializers.IntegerField()
    recent_results = serializers.IntegerField()
    referee_coverage = RefereeCoverageSerializer()


class ClubCategoryRowSerializer(serializers.Serializer):
    key = serializers.CharField()
    teams = serializers.IntegerField()
    players = serializers.IntegerField()
    sideline = serializers.IntegerField()


class ClubSeasonAggregatesSerializer(serializers.Serializer):
    categories = ClubCategoryRowSerializer(many=True)
    referees = serializers.IntegerField()
    games_played = serializers.IntegerField()
    wins = serializers.IntegerField()
    losses = serializers.IntegerField()
    ties = serializers.IntegerField()
    points_scored = serializers.IntegerField()
    points_conceded = serializers.IntegerField()


class ClubSeasonSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()


class ClubMetricsClubSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()
    display_name = serializers.CharField()
    slug = serializers.CharField()
    season = ClubSeasonSerializer(allow_null=True)
    in_window = ClubInWindowMetricsSerializer()
    season_aggregates = ClubSeasonAggregatesSerializer()


class ClubMetricsResponseSerializer(serializers.Serializer):
    window = ClubMetricsWindowSerializer()
    clubs = ClubOptionSerializer(many=True)
    club = ClubMetricsClubSerializer(allow_null=True)
