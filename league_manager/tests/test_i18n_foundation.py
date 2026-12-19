from __future__ import annotations

from pathlib import Path

from django.conf import settings
from django.core.cache import cache
from django.template import engines
from django.test import Client, SimpleTestCase, TestCase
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

    def test_settings_enable_german_and_english_with_german_as_default(self):
        self.assertEqual(settings.LANGUAGES, [("de", "Deutsch"), ("en", "English")])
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
    def test_language_switch_accepts_english(self):
        client = Client()
        response = client.post("/i18n/setlang/", {"language": "en", "next": "/"})

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], "/")
        self.assertEqual(response.cookies[settings.LANGUAGE_COOKIE_NAME].value, "en")

    # query-assertion-exempt: SimpleTestCase, no database access
    def test_language_switch_rejects_a_language_that_is_not_enabled(self):
        client = Client()
        response = client.post("/i18n/setlang/", {"language": "fr", "next": "/"})

        self.assertNotEqual(response.status_code, 500)
        self.assertEqual(response["Location"], "/")
        self.assertNotIn(settings.LANGUAGE_COOKIE_NAME, response.cookies)

    # query-assertion-exempt: SimpleTestCase, no database access
    def test_language_switch_returns_to_the_nested_page(self):
        client = Client()
        response = client.post(
            "/i18n/setlang/", {"language": "en", "next": "/gamedays/?page=2"}
        )

        self.assertEqual(response["Location"], "/gamedays/?page=2")

    # query-assertion-exempt: SimpleTestCase, no database access
    def test_language_switch_accepts_the_header_get_link(self):
        client = Client()
        response = client.get(
            "/i18n/setlang/", {"language": "en", "next": "/gamedays/"}
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], "/gamedays/")
        self.assertEqual(response.cookies[settings.LANGUAGE_COOKIE_NAME].value, "en")

    # query-assertion-exempt: SimpleTestCase, no database access
    def test_language_switch_without_a_language_keeps_the_cookie(self):
        client = Client()
        response = client.get("/i18n/setlang/")

        self.assertEqual(response.status_code, 302)
        self.assertNotIn(settings.LANGUAGE_COOKIE_NAME, response.cookies)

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


class I18nRequestLanguageTests(TestCase):
    """The django_language cookie and Accept-Language reach the rendered page
    and the API through LocaleMiddleware."""

    def setUp(self):
        super().setUp()
        # The database guard, maintenance config, site and menu lookups are
        # process-wide caches; clearing them keeps the query counts below
        # independent of test order.
        cache.clear()
        self.addCleanup(cache.clear)

    def test_page_renders_german_by_default(self):
        # 4 = database guard probe, maintenance config, site, league menu
        with self.assertNumQueries(4):
            page = self.client.get("/login/").content.decode()

        self.assertIn('<html lang="de">', page)
        self.assertIn("Hilfe", page)

    def test_page_renders_english_from_the_language_cookie(self):
        self.client.cookies[settings.LANGUAGE_COOKIE_NAME] = "en"

        with self.assertNumQueries(4):
            page = self.client.get("/login/").content.decode()

        self.assertIn('<html lang="en">', page)
        self.assertIn("Help", page)
        self.assertNotIn("Hilfe", page)

    def test_language_switcher_links_to_the_enabled_languages(self):
        self.client.cookies[settings.LANGUAGE_COOKIE_NAME] = "en"

        with self.assertNumQueries(4):
            page = self.client.get("/login/?next=/gamedays/").content.decode()

        self.assertIn("data-language-switcher", page)
        self.assertIn(
            "/i18n/setlang/?language=de&amp;next=/login/%3Fnext%3D/gamedays/", page
        )
        self.assertIn(
            "/i18n/setlang/?language=en&amp;next=/login/%3Fnext%3D/gamedays/", page
        )
        self.assertIn(">Deutsch</a>", page)
        self.assertIn(">English</a>", page)
        # exactly the active language is marked as current
        self.assertEqual(page.count('aria-current="true"'), 1)

    def test_api_error_language_follows_accept_language(self):
        # 3 = database guard probe, maintenance config, access rollout
        with self.assertNumQueries(3):
            english = self.client.post("/api/gamedays/", HTTP_ACCEPT_LANGUAGE="en")
        cache.clear()
        with self.assertNumQueries(3):
            german = self.client.post("/api/gamedays/", HTTP_ACCEPT_LANGUAGE="de")

        self.assertEqual(english.status_code, 401)
        self.assertEqual(german.status_code, 401)
        self.assertIn("Authentication credentials", english.json()["detail"])
        self.assertIn("Anmeldedaten", german.json()["detail"])
