import pytest
from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase

from league_manager.settings._env_guard import require_notifications_email_config


class EmailConfigGuardTests(SimpleTestCase):
    def test_disabled_email_needs_no_credentials(self):
        require_notifications_email_config(
            "not-active-for-tests",
            enabled=False,
            host="",
            user="",
            password="",
            sender="",
        )

    def test_enabled_email_with_credentials_passes(self):
        require_notifications_email_config(
            "not-active-for-tests",
            enabled=True,
            host="smtp.resend.com",
            user="resend",
            password="secret",
            sender="LeagueSphere <noreply@leaguesphere.app>",
        )

    def test_active_production_enabled_without_credentials_refuses(self):
        import os

        os.environ["DJANGO_SETTINGS_MODULE"] = "league_manager.settings.prod"
        with pytest.raises(ImproperlyConfigured) as excinfo:
            require_notifications_email_config(
                "league_manager.settings.prod",
                enabled=True,
                host="smtp.resend.com",
                user="",
                password="",
                sender="LeagueSphere <noreply@leaguesphere.app>",
            )
        self.assertIn("EMAIL_HOST_USER", str(excinfo.value))
        self.assertIn("EMAIL_HOST_PASSWORD", str(excinfo.value))

    def test_active_production_with_credentials_passes_and_disabled_passes(self):
        import os
        from unittest import mock

        with mock.patch.dict(
            os.environ, {"DJANGO_SETTINGS_MODULE": "league_manager.settings.prod"}
        ):
            require_notifications_email_config(
                "league_manager.settings.prod",
                enabled=False,
                host="",
                user="",
                password="",
                sender="",
            )
            require_notifications_email_config(
                "league_manager.settings.prod",
                enabled=True,
                host="smtp.resend.com",
                user="resend",
                password="secret",
                sender="LeagueSphere <noreply@leaguesphere.app>",
            )
