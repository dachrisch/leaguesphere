"""The journey backend renders German by default and English from its catalog.

The German text is the wording the UI shows today (much of it is English), so
most assertions are the same in both languages; they prove the catalog has a
filled entry instead of falling back to the semantic key.
"""

import json

from django.contrib.auth import get_user_model
from django.test import RequestFactory, SimpleTestCase, TestCase
from django.utils import translation
from rest_framework import serializers
from rest_framework.test import APIClient

from journey.menu import JourneyMenu
from journey.serializers import MAX_METADATA_BYTES, JourneyEventSerializer

User = get_user_model()


class JourneyMessageCatalogTest(SimpleTestCase):
    def test_event_name_validation_message_renders_in_both_languages(self):
        serializer = JourneyEventSerializer()
        for language, expected in (
            (
                "de",
                "event_name darf nur Buchstaben, Ziffern und Unterstriche enthalten.",
            ),
            (
                "en",
                "event_name must contain only letters, digits and underscores.",
            ),
        ):
            with translation.override(language):
                with self.assertRaises(serializers.ValidationError) as raised:
                    serializer.validate_event_name("not a name")
            assert str(raised.exception.detail[0]) == expected

    def test_metadata_validation_message_renders_with_its_placeholders(self):
        serializer = JourneyEventSerializer()
        value = {"key": "x" * MAX_METADATA_BYTES}
        size = len(json.dumps(value))
        for language in ("de", "en"):
            with translation.override(language):
                with self.assertRaises(serializers.ValidationError) as raised:
                    serializer.validate_metadata(value)
            message = str(raised.exception.detail[0])
            assert str(MAX_METADATA_BYTES) in message
            assert str(size) in message

    def test_valid_serializer_values_pass(self):
        serializer = JourneyEventSerializer()
        assert serializer.validate_event_name("gameday_opened") == "gameday_opened"
        small = {"key": "value"}
        assert serializer.validate_metadata(small) == small

    def test_menu_labels_render_in_both_languages(self):
        menu = JourneyMenu()
        request = RequestFactory().get("/")
        request.user = type("User", (), {"is_staff": True})()
        for language, expected in (("de", "Auswertungen"), ("en", "Analytics")):
            with translation.override(language):
                assert menu.get_name() == expected
                items = menu.get_menu_items(request)
            assert [item["name"] for item in items] == ["Journey Dashboard"]


class JourneyResponseCatalogTest(TestCase):
    # query-assertion-exempt: i18n rendering only; query counts are pinned by the existing view tests
    def test_days_parameter_error_renders_in_both_languages(self):
        user = User.objects.create_user("stats-user")
        client = APIClient()
        client.force_authenticate(user)
        for language, expected in (
            ("de", 'Muss aus kommagetrennten Ganzzahlen bestehen (z. B. "7,30,90")'),
            ("en", 'Must be comma-separated integers (e.g., "7,30,90")'),
        ):
            with translation.override(language):
                response = client.get(
                    "/api/journey/gameday-creation-stats/?days=seven",
                    HTTP_ACCEPT_LANGUAGE=language,
                )
            assert response.status_code == 400
            assert str(response.data["days"]) == expected

    # query-assertion-exempt: i18n rendering only; query counts are pinned by the existing view tests
    def test_permission_denied_detail_renders_in_both_languages(self):
        from access.service.rollout import set_rollout
        from core.authz import ON
        from gamedays.tests.setup_factories.request_caches import (
            pin_request_path_caches,
        )

        user = User.objects.create_user("plain-user")
        set_rollout(league="platform", area="misc", mode=ON)
        pin_request_path_caches()
        client = APIClient()
        client.force_authenticate(user)
        for language, expected in (
            ("de", "Zugriff verweigert."),
            ("en", "Permission denied."),
        ):
            with translation.override(language):
                response = client.get(
                    "/api/journey/events/stats/", HTTP_ACCEPT_LANGUAGE=language
                )
            assert response.status_code == 403
            assert str(response.data["detail"]) == expected

    # query-assertion-exempt: i18n rendering only; query counts are pinned by the existing view tests
    def test_dashboard_refusal_renders_in_both_languages(self):
        from journey.views import DASHBOARD_REFUSAL

        user = User.objects.create_user("dashboard-user")
        self.client.force_login(user)
        for language in ("de", "en"):
            with translation.override(language):
                response = self.client.get("/api/journey/dashboard/")
            assert response.status_code == 403
            assert response.content.decode() == str(DASHBOARD_REFUSAL)
