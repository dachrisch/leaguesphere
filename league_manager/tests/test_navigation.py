"""The shared navigation catalogue: sections, stable ids and account entries."""

from types import SimpleNamespace
from unittest import mock

from django.conf import settings
from django.contrib.auth.models import AnonymousUser
from django.db import connection
from django.test import RequestFactory, SimpleTestCase, TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import translation

from league_manager.context_processors import nav_catalogue
from league_manager.navigation import NavCatalogue, build_nav_catalogue
from league_manager.utils.utils import get_menu_items

DIVIDER = {"is_divider": True}


def _request(user=None, path="/"):
    request = RequestFactory().get(path)
    request.user = user if user is not None else AnonymousUser()
    return request


def _menu(name, items):
    return {"name": name, "items": items}


def _item(name, url="/x/", static=False):
    return {"name": name, "url": url, "static": static}


class SectionOrderTests(SimpleTestCase):
    def test_sections_follow_the_navbar_order_and_drop_dividers(self):
        menus = {
            "Auswertungen": _menu(
                "Auswertungen", [_item("Journey Dashboard", "/journey/")]
            ),
            "Team": _menu(
                "Team",
                [
                    _item("Team Map", "/map/"),
                    DIVIDER,
                    _item("📺 Widget einbetten", "/share/", static=True),
                ],
            ),
            "Orga": _menu("Orga", [_item("Spieltag erstellen", "/new/")]),
            "Custom Area": _menu("Custom Area", [_item("Eigenes", "/custom/")]),
            "Spieltage": _menu("Spieltage", [_item("Übersicht", "/gamedays/")]),
            "Offizielle": _menu(
                "Offizielle", [_item("Statistik", "/officials/stats/")]
            ),
            "Ligatabelle": _menu("Ligatabelle", [_item("Liga West", "/table/west/")]),
        }

        with mock.patch("league_manager.navigation.get_menu_items", return_value=menus):
            catalogue = build_nav_catalogue(_request())

        assert isinstance(catalogue, NavCatalogue)
        assert [section["key"] for section in catalogue.sections] == [
            "spieltage",
            "ligatabelle",
            "offizielle",
            "team",
            "orga",
            "auswertungen",
            "custom-area",
        ]
        team = next(
            section for section in catalogue.sections if section["key"] == "team"
        )
        assert [item["label"] for item in team["items"]] == [
            "Team Map",
            "📺 Widget einbetten",
        ]
        assert team["items"][1]["static"] is True
        assert all(
            "is_divider" not in item
            for section in catalogue.sections
            for item in section["items"]
        )
        page_entries = [entry for entry in catalogue.entries if entry["kind"] == "page"]
        assert [entry["label"] for entry in page_entries] == [
            "Übersicht",
            "Liga West",
            "Statistik",
            "Team Map",
            "📺 Widget einbetten",
            "Spieltag erstellen",
            "Journey Dashboard",
            "Eigenes",
        ]

    def test_sections_with_only_dividers_are_omitted(self):
        menus = {
            "Spieltage": _menu("Spieltage", [DIVIDER, _item(None, "/blank/")]),
            "Team": _menu("Team", [_item("Team Map", "/map/")]),
        }

        with mock.patch("league_manager.navigation.get_menu_items", return_value=menus):
            catalogue = build_nav_catalogue(_request())

        assert [section["key"] for section in catalogue.sections] == ["team"]

    def test_merged_sections_keep_one_column_and_the_first_display_name(self):
        menus = {
            "Organisation": _menu("Organisation", [_item("Backend", "/admin/")]),
            "Orga": _menu("Orga", [_item("Rollen verwalten", "/roles/")]),
        }

        with mock.patch("league_manager.navigation.get_menu_items", return_value=menus):
            catalogue = build_nav_catalogue(_request())

        assert len(catalogue.sections) == 1
        section = catalogue.sections[0]
        assert section["key"] == "orga"
        assert section["name"] == "Organisation"
        assert [item["id"] for item in section["items"]] == [
            "orga-gamedays-menu-backend",
            "orga-access-menu-rollen-verwalten",
        ]

    def test_labels_without_a_slug_fall_back_to_item(self):
        menus = {"🎉": _menu("🎉", [_item("🎉", "/party/")])}

        with mock.patch("league_manager.navigation.get_menu_items", return_value=menus):
            catalogue = build_nav_catalogue(_request())

        assert catalogue.sections[0]["key"] == "item"
        assert catalogue.sections[0]["items"][0]["id"] == "item-item"


class StableIdTests(SimpleTestCase):
    def test_ids_are_stable_across_languages(self):
        german_menus = {
            "Spieltage": _menu("Spieltage", [_item("Übersicht", "/gamedays/")]),
            "Orga": _menu("Orga", [_item("Spieltag erstellen", "/new/")]),
        }
        english_menus = {
            "Gamedays": _menu("Gamedays", [_item("Overview", "/gamedays/")]),
            "Organisation": _menu("Organisation", [_item("Create gameday", "/new/")]),
        }

        with (
            translation.override("de"),
            mock.patch(
                "league_manager.navigation.get_menu_items",
                return_value=german_menus,
            ),
        ):
            german = build_nav_catalogue(_request())
        with (
            translation.override("en"),
            mock.patch(
                "league_manager.navigation.get_menu_items",
                return_value=english_menus,
            ),
        ):
            english = build_nav_catalogue(_request())

        assert [entry["id"] for entry in german.entries] == [
            entry["id"] for entry in english.entries
        ]
        assert [entry["id"] for entry in german.entries if entry["kind"] == "page"] == [
            "spieltage-gamedays-menu-overview",
            "orga-gamedays-menu-create-gameday",
        ]
        assert "erstellen" not in german.entries[0]["id"]
        assert "spieltag" not in german.entries[1]["id"]
        assert "create" in german.entries[1]["id"]

    def test_duplicate_labels_in_a_section_still_get_unique_stable_ids(self):
        menus = {
            "Orga": _menu(
                "Orga",
                [
                    _item("offene Transfers", "/roster/transfer/list/"),
                    _item("offene Transfers", "/roster/transfer/list/?all=1"),
                ],
            )
        }

        with mock.patch("league_manager.navigation.get_menu_items", return_value=menus):
            first = build_nav_catalogue(_request())
            second = build_nav_catalogue(_request())

        ids = [item["id"] for item in first.sections[0]["items"]]
        assert ids == [item["id"] for item in second.sections[0]["items"]]
        assert len(ids) == len(set(ids)) == 2


class AccountEntryTests(SimpleTestCase):
    def _build(self, user, access=None):
        request = _request(user)
        menus = {"Spieltage": _menu("Spieltage", [_item("Übersicht", "/gamedays/")])}
        with (
            mock.patch("league_manager.navigation.get_menu_items", return_value=menus),
            mock.patch("league_manager.navigation._access_header", return_value=access),
        ):
            return build_nav_catalogue(request)

    def _accounts(self, catalogue):
        return {
            entry["id"]: entry
            for entry in catalogue.entries
            if entry["kind"] == "account"
        }

    def test_guest_gets_language_help_and_sign_in(self):
        with translation.override("de"):
            catalogue = self._build(AnonymousUser())

        accounts = self._accounts(catalogue)
        assert set(accounts) == {
            "account-league-manager-nav-switch-language",
            "account-league-manager-nav-help",
            "account-league-manager-nav-sign-in",
        }
        assert accounts["account-league-manager-nav-sign-in"]["label"] == "Anmelden"
        assert accounts["account-league-manager-nav-sign-in"]["url"] == reverse("login")
        assert accounts["account-league-manager-nav-sign-in"]["section"] == "Konto"
        assert accounts["account-league-manager-nav-help"]["url"] == reverse(
            "help-index"
        )
        language = accounts["account-league-manager-nav-switch-language"]
        assert language["url"].startswith(reverse("set_language") + "?")
        assert "language=en" in language["url"]
        assert "next=%2F" in language["url"]
        assert all(entry.get("method") != "post" for entry in accounts.values())

    def test_authenticated_user_without_access_header_gets_help_and_logout(self):
        user = SimpleNamespace(is_authenticated=True)
        with translation.override("de"):
            catalogue = self._build(user, access=None)

        accounts = self._accounts(catalogue)
        assert set(accounts) == {
            "account-league-manager-nav-switch-language",
            "account-league-manager-nav-help",
            "account-league-manager-nav-logout",
        }
        logout = accounts["account-league-manager-nav-logout"]
        assert logout["label"] == "Abmelden"
        assert logout["url"] == reverse("logout")
        assert logout["method"] == "post"
        assert logout["section"] == "Konto"

    def test_authenticated_user_with_access_header_gets_access_and_requests(self):
        user = SimpleNamespace(is_authenticated=True)
        access = {
            "my_url": reverse("access-my"),
            "inbox_url": reverse("access-inbox"),
            "count": 2,
        }
        with translation.override("de"):
            catalogue = self._build(user, access=access)

        accounts = self._accounts(catalogue)
        assert "account-league-manager-nav-my-accesses" in accounts
        assert "account-league-manager-nav-requests" in accounts
        my_access = accounts["account-league-manager-nav-my-accesses"]
        assert my_access["label"] == "Meine Zugänge"
        assert my_access["url"] == access["my_url"]
        requests = accounts["account-league-manager-nav-requests"]
        assert requests["label"] == "Anfragen"
        assert requests["url"] == access["inbox_url"]
        assert "account-league-manager-nav-logout" in accounts

    def test_inbox_entry_is_omitted_without_an_inbox_url(self):
        user = SimpleNamespace(is_authenticated=True)
        access = {"my_url": reverse("access-my"), "inbox_url": None, "count": 0}
        with translation.override("de"):
            catalogue = self._build(user, access=access)

        accounts = self._accounts(catalogue)
        assert "account-league-manager-nav-my-accesses" in accounts
        assert "account-league-manager-nav-requests" not in accounts

    def test_english_labels_come_from_the_catalog(self):
        with translation.override("en"):
            catalogue = self._build(AnonymousUser())

        accounts = self._accounts(catalogue)
        assert accounts["account-league-manager-nav-sign-in"]["label"] == "Sign in"
        assert accounts["account-league-manager-nav-help"]["section"] == "Account"
        assert (
            accounts["account-league-manager-nav-switch-language"]["label"]
            == "Switch language"
        )

    def test_single_language_catalogue_has_no_language_switch(self):
        user = SimpleNamespace(is_authenticated=True)
        with (
            translation.override("de"),
            mock.patch.object(
                settings,
                "LANGUAGES",
                [("de", "Deutsch")],
            ),
        ):
            catalogue = self._build(user, access=None)

        accounts = self._accounts(catalogue)
        assert "account-league-manager-nav-switch-language" not in accounts
        assert "account-league-manager-nav-help" in accounts


class NavCatalogueContextProcessorTests(SimpleTestCase):
    def test_context_processor_is_registered(self):
        processors = settings.TEMPLATES[0]["OPTIONS"]["context_processors"]
        assert "league_manager.context_processors.nav_catalogue" in processors

    def test_catalogue_is_built_lazily(self):
        request = _request()
        catalogue = NavCatalogue(
            sections=[{"key": "team", "name": "Team", "items": []}],
            entries=[],
        )
        with mock.patch(
            "league_manager.context_processors.build_nav_catalogue",
            return_value=catalogue,
        ) as build:
            context = nav_catalogue(request)
            lazy = context["nav_catalogue"]
            build.assert_not_called()
            assert lazy.sections == catalogue.sections
            build.assert_called_once_with(request)


class NavCatalogueQueryTests(TestCase):
    def test_building_adds_no_queries_beyond_get_menu_items(self):
        users = (
            AnonymousUser(),
            SimpleNamespace(
                is_authenticated=True,
                is_staff=True,
                is_superuser=True,
            ),
        )
        for user in users:
            request = _request(user)
            with CaptureQueriesContext(connection) as baseline:
                get_menu_items(request)
            with self.assertNumQueries(len(baseline)):
                catalogue = build_nav_catalogue(request)
            assert catalogue.sections

    def test_staff_only_items_are_absent_for_anonymous_users(self):
        request = _request(AnonymousUser())
        with CaptureQueriesContext(connection) as baseline:
            get_menu_items(request)
        with self.assertNumQueries(len(baseline)):
            catalogue = build_nav_catalogue(request)

        section_keys = {section["key"] for section in catalogue.sections}
        page_ids = {
            entry["id"] for entry in catalogue.entries if entry["kind"] == "page"
        }
        assert "orga" not in section_keys
        assert "auswertungen" not in section_keys
        assert not any(entry_id.startswith("orga-") for entry_id in page_ids)
        assert "spieltage-gamedays-menu-view-gameday" not in page_ids
        assert "team-passcheck-menu-create-player" not in page_ids
        assert "account-league-manager-nav-logout" not in {
            entry["id"] for entry in catalogue.entries
        }
