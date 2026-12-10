"""Response shapes of the membership endpoints (R1-6, R27).

Plain serializers: the endpoints build their payload from the grants, not
from a model. They exist so the OpenAPI schema and the ls-client types name
the shapes the frontend guards read.
"""

from rest_framework import serializers

from access.actions import GRANTABLE_ACTIONS, PRESET_KEYS


class MeTeamSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()


class MeLeagueSerializer(serializers.Serializer):
    """One league the actor belongs to, with the presets held there."""

    slug = serializers.CharField()
    name = serializers.CharField()
    roles = serializers.ListField(child=serializers.ChoiceField(PRESET_KEYS))
    teams = MeTeamSerializer(many=True)


class MeTeamActionsSerializer(MeTeamSerializer):
    actions = serializers.ListField(child=serializers.ChoiceField(GRANTABLE_ACTIONS))


class MePermissionsSerializer(serializers.Serializer):
    """The actions the actor holds in one league (or only platform-wide)."""

    league = serializers.CharField(allow_null=True)
    actions = serializers.ListField(child=serializers.ChoiceField(GRANTABLE_ACTIONS))
    teams = MeTeamActionsSerializer(many=True)
