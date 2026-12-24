"""gameevents renders German by default and English from its catalog.

The de catalog carries the wording the API shows today; the English
assertions prove the en catalog is filled for the same keys. Field keys and
event wire values are not translated and stay as they are.
"""

import pytest
from django.test import TestCase
from django.utils import translation
from rest_framework.exceptions import ValidationError

from gameevents.api.serializers import _offline_recorded_by, parse_event_request
from gameevents.api.views import V1_OWNED_DETAIL


def _request_detail(data):
    with pytest.raises(ValidationError) as caught:
        parse_event_request(data)
    detail = caught.value.detail["detail"]
    return str(detail[0] if isinstance(detail, list) else detail)


class GameeventsCatalogRenderTest(TestCase):
    def test_serializer_details_follow_the_active_language(self):
        with self.assertNumQueries(0):
            with translation.override("de"):
                assert (
                    _request_detail("not a dict") == "ein JSON-Objekt ist erforderlich"
                )
                assert _request_detail({"event": [], "events": []}) == (
                    "genau eines von 'events' (Envelopes) oder 'event' "
                    "(das alte Gamelog-Payload) senden"
                )
            with translation.override("en"):
                assert _request_detail("not a dict") == "a JSON object is required"
                assert _request_detail({"event": [], "events": []}) == (
                    "send exactly one of 'events' (envelopes) or 'event' "
                    "(the legacy gamelog payload)"
                )

    def test_offline_claim_validation_edges(self):
        with self.assertNumQueries(0):
            assert _offline_recorded_by({"offline_recorded_by": None}) is None
            assert _offline_recorded_by({"offline_recorded_by": "  "}) is None
            with pytest.raises(ValidationError) as non_string:
                _offline_recorded_by({"offline_recorded_by": 5})
            with pytest.raises(ValidationError) as too_long:
                _offline_recorded_by({"offline_recorded_by": "x" * 151})

        assert "muss ein Text sein" in str(non_string.value.detail)
        assert "darf höchstens 150 Zeichen lang sein" in str(too_long.value.detail)

    def test_v1_owned_detail_follows_the_active_language(self):
        with self.assertNumQueries(0):
            with translation.override("de"):
                assert str(V1_OWNED_DETAIL) == (
                    "Dieses Spiel wurde in der alten Scorecard begonnen. "
                    "Bitte dort zu Ende führen."
                )
            with translation.override("en"):
                assert str(V1_OWNED_DETAIL) == (
                    "This game was started in the old scorecard. "
                    "Please finish it there."
                )
