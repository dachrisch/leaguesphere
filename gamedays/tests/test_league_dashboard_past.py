"""The past gamedays tile of the league dashboard."""

import datetime
from unittest.mock import patch

from django.core.cache import cache, caches
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone, translation
from django.utils.html import strip_tags

from gamedays.constants import (
    LEAGUE_GAMEDAY_DETAIL,
    LEAGUE_GAMEDAY_LIST_AND_YEAR_AND_LEAGUE,
)
from gamedays.tests.setup_factories.request_caches import pin_liveticker_status_cache
from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    LeagueFactory,
    SeasonFactory,
)

LEAGUE = "Test_League (A)"


class PastGamedaysTileTest(TestCase):
    def setUp(self):
        now = timezone.make_aware(datetime.datetime(2025, 6, 15, 12, 0))
        patcher = patch("django.utils.timezone.now", return_value=now)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.season = SeasonFactory(name="2025")
        self.league = LeagueFactory(name=LEAGUE)

    def _gameday(self, month, name):
        return GamedayFactory(
            name=name,
            date=datetime.date(2025, month, 1),
            league=self.league,
            season=self.season,
        )

    def _get(self, query="", language="en"):
        url = reverse(
            LEAGUE_GAMEDAY_LIST_AND_YEAR_AND_LEAGUE,
            kwargs={"season": 2025, "league": LEAGUE},
        )
        cache.clear()
        caches["snapshot"].clear()
        pin_liveticker_status_cache()
        with translation.override(language):
            return self.client.get(url + query, HTTP_ACCEPT_LANGUAGE=language)

    def _tile(self, response):
        """The visible text of the past gamedays tile."""
        html = response.content.decode().split('id="past-gamedays"', 1)[1]
        html = html.split("<footer", 1)[0]
        return " ".join(strip_tags("<div " + html).split())

    def test_only_the_latest_three_are_shown_with_a_link_to_all(self):
        gamedays = [self._gameday(month, f"Past {month}") for month in (1, 2, 3, 4)]

        with self.assertNumQueries(15):
            response = self._get()

        tile = self._tile(response)
        assert tile.index("Past 4") < tile.index("Past 3") < tile.index("Past 2")
        assert "Past 1" not in tile
        assert "Past gamedays" in tile
        assert "Show all 4" in tile
        assert "Results" in tile
        self.assertContains(response, 'href="?showAllGames=true#past-gamedays"')
        self.assertContains(
            response, reverse(LEAGUE_GAMEDAY_DETAIL, args=[gamedays[3].pk])
        )

    def test_show_all_lists_every_past_gameday(self):
        for month in (1, 2, 3, 4, 5):
            self._gameday(month, f"Past {month}")

        with self.assertNumQueries(15):
            response = self._get("?showAllGames=true")

        tile = self._tile(response)
        assert all(f"Past {month}" in tile for month in (1, 2, 3, 4, 5))
        assert "Show all" not in tile
        assert "Show fewer" in tile
        self.assertContains(response, 'href="?#past-gamedays"')

    def test_three_gamedays_need_no_show_all_link(self):
        for month in (1, 2, 3):
            self._gameday(month, f"Past {month}")

        with self.assertNumQueries(15):
            response = self._get()

        assert "Show all" not in self._tile(response)

        with self.assertNumQueries(15):
            response = self._get("?showAllGames=true")

        assert "Show fewer" not in self._tile(response)

    def test_without_past_gamedays_there_is_no_tile(self):
        self._gameday(9, "Future")

        with self.assertNumQueries(15):
            response = self._get()

        self.assertNotContains(response, 'id="past-gamedays"')

    def test_tile_is_german(self):
        for month in (1, 2, 3, 4):
            self._gameday(month, f"Past {month}")

        with self.assertNumQueries(15):
            response = self._get(language="de")

        tile = self._tile(response)
        assert "Vergangene Spieltage" in tile
        assert "Alle 4 anzeigen" in tile
        assert "Ergebnisse" in tile
