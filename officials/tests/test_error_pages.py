"""Requests that used to answer with a 500 on the officials pages."""

from unittest.mock import patch

import requests
from django.contrib.auth.models import User
from django.contrib.messages import get_messages
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from officials.menu import OfficialsMenu
from officials.selfservice.navigation import season_from_request
from officials.service.official_service import OfficialService
from officials.urls import (
    OFFICIALS_GAMEOFFICIAL_EXTERNAL_CREATE,
    OFFICIALS_GAMEOFFICIAL_INTERNAL_CREATE,
    OFFICIALS_LICENSE_CHECK,
    OFFICIALS_LIST_FOR_ALL_TEAMS,
)

UNKNOWN = 999999


class OfficialsErrorPagesTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser("root")

    def setUp(self):
        pin_request_path_caches()

    def test_unknown_teams_and_officials_answer_404(self):
        for path in (
            f"/officials/team/{UNKNOWN}/gamelist/",
            f"/officials/profile/{UNKNOWN}/license/",
            f"/officials/profile/{UNKNOWN}/gamelist/2026/",
        ):
            with self.subTest(path):
                with self.assertNumQueries(2):
                    response = self.client.get(path)
                assert response.status_code == 404

    def test_a_post_without_entries_is_a_form_error(self):
        self.client.force_login(self.admin)
        for name in (
            OFFICIALS_GAMEOFFICIAL_INTERNAL_CREATE,
            OFFICIALS_GAMEOFFICIAL_EXTERNAL_CREATE,
        ):
            with self.subTest(name):
                with self.assertNumQueries(4):
                    response = self.client.post(reverse(name), {})
                assert response.status_code == 200
                assert "entries" in response.context["form"].errors

    def license_check(self, error, queries):
        self.client.force_login(self.admin)
        with patch.object(
            OfficialService, "get_game_count_for_license", side_effect=error
        ):
            with self.assertNumQueries(queries):
                return self.client.get(reverse(OFFICIALS_LICENSE_CHECK, args=[15]))

    # query-assertion-exempt: license_check() pins the count of every request
    def test_the_license_check_reports_a_missing_moodle(self):
        for error in (requests.exceptions.MissingSchema("x"), requests.Timeout("x")):
            with self.subTest(type(error)):
                response = self.license_check(error, 3)
                self.assertRedirects(
                    response,
                    reverse(OFFICIALS_LIST_FOR_ALL_TEAMS),
                    fetch_redirect_response=False,
                )
                assert list(get_messages(response.wsgi_request))

    # query-assertion-exempt: license_check() pins the count of every request
    def test_the_license_check_of_an_unknown_course_is_a_404(self):
        assert self.license_check(IndexError(), 4).status_code == 404

    def test_the_menu_offers_the_license_check_only_with_moodle(self):
        request = RequestFactory().get("/")
        request.user = self.admin
        for url, offered in ((None, False), ("https://moodle.example", True)):
            with self.subTest(url), override_settings(MOODLE_URL=url):
                with self.assertNumQueries(0):
                    items = OfficialsMenu().get_menu_items(request)
                keys = [item.get("key") for item in items]
                assert ("officials.menu.moodle_license_check" in keys) is offered


class SeasonFromRequestTest(SimpleTestCase):
    def test_an_impossible_season_falls_back_to_today(self):
        factory = RequestFactory()
        today = season_from_request(factory.get("/"))
        assert season_from_request(factory.get("/", {"season": "2020"})) == 2020
        for raw in ("abc", "0", "9" * 20):
            assert season_from_request(factory.get("/", {"season": raw})) == today
