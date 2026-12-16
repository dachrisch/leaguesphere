import json
import re

from rest_framework import serializers
from django.utils.translation import gettext as _
from .models import Journey, JourneyEvent

# Event names follow a loose "<area>_<action>" convention that grows with
# the features, so reject garbage rather than pin a fixed enum.
EVENT_NAME_PATTERN = re.compile(r"^[a-zA-Z0-9_]+$")

MAX_METADATA_BYTES = 4096


class JourneyEventSerializer(serializers.ModelSerializer):
    class Meta:
        model = JourneyEvent
        fields = ["id", "event_name", "metadata", "created_at"]
        read_only_fields = ["id", "created_at"]

    def validate_event_name(self, value):
        if not EVENT_NAME_PATTERN.match(value):
            raise serializers.ValidationError(_("journey.events.event_name_invalid"))
        return value

    def validate_metadata(self, value):
        size = len(json.dumps(value))
        if size > MAX_METADATA_BYTES:
            raise serializers.ValidationError(
                _("journey.events.metadata_too_large")
                % {"max": MAX_METADATA_BYTES, "size": size}
            )
        return value


class JourneySerializer(serializers.ModelSerializer):
    events = JourneyEventSerializer(many=True, read_only=True)

    class Meta:
        model = Journey
        fields = ["id", "user", "started_at", "ended_at", "events"]
        read_only_fields = ["id", "started_at", "ended_at"]
