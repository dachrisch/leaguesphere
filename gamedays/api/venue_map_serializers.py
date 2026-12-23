"""drf-spectacular response contract for the public venue map endpoint."""

from rest_framework import serializers


class VenueMapClubSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()
    display_name = serializers.CharField()
    slug = serializers.CharField()
    url = serializers.CharField()


class VenueMapAssociationSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    abbr = serializers.CharField()
    name = serializers.CharField()


class VenueMapLeagueSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()
    slug = serializers.CharField()


class VenueMapVenueSerializer(serializers.Serializer):
    name = serializers.CharField(allow_blank=True)
    street = serializers.CharField(allow_blank=True)
    postal_code = serializers.CharField(allow_blank=True)
    city = serializers.CharField(allow_blank=True)
    country = serializers.CharField(allow_blank=True)
    address = serializers.CharField(allow_blank=True)
    latitude = serializers.FloatField()
    longitude = serializers.FloatField()


class VenueMapTeamSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()
    display_name = serializers.CharField()
    category = serializers.CharField(allow_blank=True)
    category_label = serializers.CharField(allow_blank=True)


class VenueMapGamedaySerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()
    date = serializers.CharField()
    start = serializers.CharField()
    league = serializers.IntegerField()
    league_display = serializers.CharField()
    season = serializers.IntegerField()
    season_display = serializers.CharField()
    url = serializers.CharField()


class VenueMapMarkerSerializer(serializers.Serializer):
    club = VenueMapClubSerializer()
    association = VenueMapAssociationSerializer(allow_null=True)
    venue = VenueMapVenueSerializer()
    teams = VenueMapTeamSerializer(many=True)
    leagues = VenueMapLeagueSerializer(many=True)
    next_gameday = VenueMapGamedaySerializer(allow_null=True)


class VenueMapCoverageSerializer(serializers.Serializer):
    club = VenueMapClubSerializer()
    association = VenueMapAssociationSerializer(allow_null=True)
    venue_address = serializers.CharField(allow_blank=True)
    reason = serializers.ChoiceField(choices=["missing_venue", "missing_coordinates"])


class VenueMapResponseSerializer(serializers.Serializer):
    markers = VenueMapMarkerSerializer(many=True)
    coverage = VenueMapCoverageSerializer(many=True)
