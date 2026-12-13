from __future__ import annotations

from pathlib import Path

from django.conf import settings
from django.core.cache import cache
from django.template import engines
from django.test import Client, SimpleTestCase
from django.utils import translation
from django.utils.translation import gettext_noop

from league_manager.constants import (
    MAINTENANCE_CONFIG_CACHE_KEY,
    MAINTENANCE_SCOPE_OFF,
)

TEST_CATALOG_MESSAGE = gettext_noop("league_manager.foundation.test_greeting")


class I18nFoundationTests(SimpleTestCase):
    def setUp(self):
        super().setUp()
        # DatabaseGuardMiddleware otherwise intercepts every request in a
        # SimpleTestCase (its SELECT 1 probe is blocked) and the language
        # view is never reached. Prime its cached probe, and the maintenance
        # config it would otherwise load from the DB, so requests reach the
        # view without touching the database.
        cache.set("db_connection_status", True, 60)
        cache.set(
            MAINTENANCE_CONFIG_CACHE_KEY,
            {"scope": MAINTENANCE_SCOPE_OFF, "patterns": []},
            60,
        )
        self.addCleanup(cache.delete, "db_connection_status")
        self.addCleanup(cache.delete, MAINTENANCE_CONFIG_CACHE_KEY)

    def test_settings_keep_german_as_the_only_public_language(self):
        self.assertEqual(settings.LANGUAGES, [("de", "Deutsch")])
        self.assertEqual(settings.LANGUAGE_CODE, "de")
        self.assertEqual(settings.LOCALE_PATHS, [settings.BASE_DIR / "locale"])

    def test_locale_middleware_is_between_session_and_common(self):
        middleware = settings.MIDDLEWARE
        self.assertLess(
            middleware.index("django.contrib.sessions.middleware.SessionMiddleware"),
            middleware.index("django.middleware.locale.LocaleMiddleware"),
        )
        self.assertLess(
            middleware.index("django.middleware.locale.LocaleMiddleware"),
            middleware.index("django.middleware.common.CommonMiddleware"),
        )

    # query-assertion-exempt: SimpleTestCase, no database access
    def test_language_switch_accepts_german(self):
        client = Client()
        response = client.post("/i18n/setlang/", {"language": "de", "next": "/"})

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], "/")
        self.assertEqual(response.cookies[settings.LANGUAGE_COOKIE_NAME].value, "de")

    # query-assertion-exempt: SimpleTestCase, no database access
    def test_language_switch_rejects_english_while_it_is_not_enabled(self):
        client = Client()
        response = client.post("/i18n/setlang/", {"language": "en", "next": "/"})

        self.assertNotEqual(response.status_code, 500)
        self.assertEqual(response["Location"], "/")
        self.assertNotIn(settings.LANGUAGE_COOKIE_NAME, response.cookies)
        page = client.get("/health/version/")
        self.assertEqual(page.wsgi_request.LANGUAGE_CODE, "de")

    # query-assertion-exempt: SimpleTestCase, no database access
    def test_language_switch_rejects_open_redirect_next(self):
        client = Client()
        response = client.post(
            "/i18n/setlang/",
            {"language": "de", "next": "https://evil.example/phish"},
        )

        self.assertEqual(response["Location"], "/")

    def test_compiled_catalog_check_is_registered(self):
        from django.core.checks import Tags
        from django.core.checks.registry import registry

        from league_manager.checks import compiled_catalog_check

        self.assertIn(compiled_catalog_check, registry.get_checks(Tags.translation))

    def test_english_translation_is_available_to_explicit_overrides(self):
        template = engines["django"].from_string(
            "{% load i18n %}{% translate 'league_manager.foundation.test_greeting' %}"
        )

        with translation.override("en"):
            self.assertEqual(template.render(), "Hello")

    def test_missing_compiled_catalog_is_reported_by_system_check(self):
        from tempfile import TemporaryDirectory
        from unittest.mock import patch

        from django.core.checks import Warning

        from league_manager.checks import compiled_catalog_check

        with TemporaryDirectory() as directory:
            locale_path = Path(directory)
            source = locale_path / "en/LC_MESSAGES/django.po"
            source.parent.mkdir(parents=True)
            source.write_text("", encoding="utf-8")
            with (
                self.settings(
                    LANGUAGES=[("de", "Deutsch"), ("en", "English")],
                    LOCALE_PATHS=[locale_path],
                ),
                patch("league_manager.checks.apps.get_app_configs", return_value=[]),
            ):
                warnings = compiled_catalog_check(app_configs=None)
                self.assertEqual([warning.id for warning in warnings], ["i18n.W001"])
                self.assertTrue(all(isinstance(w, Warning) for w in warnings))
                source.with_suffix(".mo").write_bytes(b"compiled")
                self.assertEqual(compiled_catalog_check(app_configs=None), [])

    def test_missing_compiled_catalog_in_an_app_locale_is_reported(self):
        from tempfile import TemporaryDirectory
        from types import SimpleNamespace
        from unittest.mock import patch

        from league_manager.checks import compiled_catalog_check

        with TemporaryDirectory() as directory:
            source = Path(directory) / "locale/en/LC_MESSAGES/django.po"
            source.parent.mkdir(parents=True)
            source.write_text("", encoding="utf-8")
            app_config = SimpleNamespace(path=directory)
            with (
                self.settings(
                    LANGUAGES=[("en", "English")],
                    LOCALE_PATHS=[],
                ),
                patch(
                    "league_manager.checks.apps.get_app_configs",
                    return_value=[app_config],
                ),
            ):
                warnings = compiled_catalog_check(app_configs=None)
                self.assertEqual([warning.id for warning in warnings], ["i18n.W001"])
                self.assertIn(str(source.with_suffix(".mo")), warnings[0].msg)
                source.with_suffix(".mo").write_bytes(b"compiled")
                self.assertEqual(compiled_catalog_check(app_configs=None), [])

    def test_app_locale_already_in_locale_paths_is_not_duplicated(self):
        from tempfile import TemporaryDirectory
        from types import SimpleNamespace
        from unittest.mock import patch

        from league_manager.checks import compiled_catalog_check

        with TemporaryDirectory() as directory:
            locale_path = Path(directory) / "locale"
            source = locale_path / "en/LC_MESSAGES/django.po"
            source.parent.mkdir(parents=True)
            source.write_text("", encoding="utf-8")
            app_config = SimpleNamespace(path=directory)
            with (
                self.settings(
                    LANGUAGES=[("en", "English")],
                    LOCALE_PATHS=[locale_path],
                ),
                patch(
                    "league_manager.checks.apps.get_app_configs",
                    return_value=[app_config],
                ),
            ):
                warnings = compiled_catalog_check(app_configs=None)
                self.assertEqual([warning.id for warning in warnings], ["i18n.W001"])
