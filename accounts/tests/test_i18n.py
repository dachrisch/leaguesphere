"""English rendering of account API errors (backend i18n extraction)."""

from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import translation
from rest_framework.test import APIClient

PASSWORD = "Correct-Horse-Battery-9"


class LoginErrorMessageTranslationTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        User.objects.create_user("member", "member@example.org", PASSWORD)

    # query-assertion-exempt: i18n behavior test; query budgets are asserted in test_auth_api.py
    def test_login_error_message_is_extracted_at_request_time(self):
        with (
            translation.override("en"),
            patch(
                "accounts.serializers.gettext", side_effect=lambda text: f"[en] {text}"
            ) as gettext,
        ):
            response = self.client.post(
                reverse("accounts-login"),
                {"username": "member", "password": "wrong"},
                format="json",
            )

        assert response.status_code == 400
        assert (
            response.data["non_field_errors"][0]
            == "[en] accounts.login.invalid_credentials"
        )
        gettext.assert_called_once_with("accounts.login.invalid_credentials")
