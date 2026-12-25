"""The all-leagues gameday list: compact rows by date and the year fallback.

The two views, the today block and the pages are in
``test_gameday_list_views.py``.
"""

import datetime
from unittest.mock import patch

from django.core.cache import cache, caches
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone, translation
from django.utils.html import strip_tags

from gamedays.constants import (
    LEAGUE_GAMEDAY_DETAIL,
    LEAGUE_GAMEDAY_LIST,
    LEAGUE_GAMEDAY_LIST_AND_YEAR,
    LEAGUE_GAMEDAY_LIST_AND_YEAR_AND_LEAGUE,
    LEAGUE_SEASON_LIST,
)
from gamedays.models import Gameday
from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    GameinfoFactory,
    LeagueFactory,
    SeasonFactory,
    UserFactory,
)

YEAR = 2025


@override_settings(LIVETICKER_V2_ENABLED=True, TIME_ZONE="Europe/Berlin")
class CompactGamedayListTest(TestCase):
    def setUp(self):
        now = timezone.make_aware(datetime.datetime(YEAR, 6, 15, 12, 0))
        patcher = patch("django.utils.timezone.now", return_value=now)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.season = SeasonFactory(name=str(YEAR))
        self.league = LeagueFactory(name="North League")

    def _gameday(self, month=9, day=19, year=YEAR, **kwargs):
        kwargs.setdefault("league", self.league)
        return GamedayFactory(
            date=datetime.date(year, month, day), season=self.season, **kwargs
        )

    def _get(self, season=None, query="", language="en"):
        if season is None:
            url = reverse(LEAGUE_GAMEDAY_LIST)
        else:
            url = reverse(LEAGUE_GAMEDAY_LIST_AND_YEAR, kwargs={"season": season})
        cache.clear()
        caches["snapshot"].clear()
        with translation.override(language):
            return self.client.get(url + query, HTTP_ACCEPT_LANGUAGE=language)

    def _text(self, response):
        body = response.content.decode().split("</header>", 1)[-1]
        return " ".join(strip_tags(body).split())

    def test_rows_are_grouped_under_one_heading_per_date(self):
        south = LeagueFactory(name="South League")
        first = self._gameday(name="Gameday 7", address="Ostfeld")
        GameinfoFactory(gameday=first)
        GameinfoFactory(gameday=first)
        self._gameday(name="Gameday 5", league=south, address="Talbach")
        self._gameday(month=10, day=11, name="Gameday 8", address="")

        with self.assertNumQueries(7):
            response = self._get()

        text = self._text(response)
        assert text.count("Friday, September 19") == 1
        assert text.count("Saturday, October 11") == 1
        assert (
            text.index("Friday, September 19")
            < text.index("Gameday 5 South League · Talbach 0 games")
            < text.index("Gameday 7 North League · Ostfeld 2 games")
            < text.index("Saturday, October 11")
            < text.index("Gameday 8 North League 0 games")
        )
        self.assertContains(response, reverse(LEAGUE_GAMEDAY_DETAIL, args=[first.pk]))

    def test_todays_gameday_links_to_its_page_and_its_ticker(self):
        today = self._gameday(month=6, day=15, name="Live Day", address="Ostfeld")
        GameinfoFactory(gameday=today, status="1. Halbzeit")

        with self.assertNumQueries(7):
            response = self._get()

        self.assertContains(response, reverse(LEAGUE_GAMEDAY_DETAIL, args=[today.pk]))
        self.assertContains(response, "gb gb--live")
        text = self._text(response)
        assert "Live Day LIVE North League Start 10:00 Ostfeld 1 game" in text

    def test_heading_and_dates_are_german(self):
        self._gameday()

        with self.assertNumQueries(7):
            response = self._get(language="de")

        text = self._text(response)
        assert "Spieltage" in text
        assert "Freitag, 19. September" in text

    def test_season_select_and_league_links(self):
        self._gameday()
        self._gameday(year=YEAR - 1)

        with self.assertNumQueries(7):
            response = self._get()

        current = reverse(LEAGUE_GAMEDAY_LIST_AND_YEAR, kwargs={"season": YEAR})
        previous = reverse(LEAGUE_GAMEDAY_LIST_AND_YEAR, kwargs={"season": YEAR - 1})
        self.assertContains(
            response,
            f'<a class="dropdown-item active" href="{current}" '
            f'aria-current="page">{YEAR}</a>',
            html=True,
        )
        self.assertContains(
            response,
            f'<a class="dropdown-item" href="{previous}">{YEAR - 1}</a>',
            html=True,
        )
        self.assertNotContains(response, "onchange")
        league_url = reverse(
            LEAGUE_GAMEDAY_LIST_AND_YEAR_AND_LEAGUE,
            kwargs={"season": YEAR, "league": "North League"},
        )
        self.assertContains(response, f'href="{league_url}"')

    def test_without_a_year_the_latest_year_with_gamedays_is_shown(self):
        self._gameday(year=YEAR - 3, name="Oldest")
        self._gameday(year=YEAR - 2, name="Latest")

        with self.assertNumQueries(8):
            response = self._get()

        assert response.context["selected_season"] == YEAR - 2
        text = self._text(response)
        assert text.index("Latest") < text.index("Oldest")

    def test_drafts_do_not_count_for_the_year_fallback(self):
        self._gameday(status=Gameday.STATUS_DRAFT, name="Hidden Day")
        self._gameday(year=YEAR - 1, name="Visible")

        with self.assertNumQueries(8):
            response = self._get()

        assert response.context["selected_season"] == YEAR - 1
        self.assertNotContains(response, "Hidden Day")

    def test_an_asked_for_year_without_gamedays_stays(self):
        self._gameday(year=YEAR - 1)

        with self.assertNumQueries(8):
            response = self._get(season=YEAR)

        assert response.context["selected_season"] == YEAR
        assert "No gamedays yet." in self._text(response)
        current = reverse(LEAGUE_GAMEDAY_LIST_AND_YEAR, kwargs={"season": YEAR})
        self.assertContains(
            response,
            f'<a class="dropdown-item active" href="{current}" '
            f'aria-current="page">{YEAR}</a>',
            html=True,
        )

    def test_the_season_setup_link_is_for_admins(self):
        self._gameday()
        url = reverse(LEAGUE_SEASON_LIST)
        body = lambda response: response.content.decode().split("</header>", 1)[-1]

        with self.assertNumQueries(7):
            visitor = self._get()
        self.client.force_login(UserFactory(is_staff=True))
        with self.assertNumQueries(10):
            staff = self._get()

        assert f'href="{url}"' not in body(visitor)
        assert f'href="{url}"' in body(staff)

    def test_an_empty_database_shows_the_current_year(self):
        with self.assertNumQueries(8):
            response = self._get()

        assert response.context["selected_season"] == YEAR

    def test_query_count_does_not_grow_with_the_rows(self):
        GameinfoFactory(gameday=self._gameday())
        with self.assertNumQueries(7):
            self._get()

        for month in (7, 8, 10, 11):
            GameinfoFactory(
                gameday=self._gameday(
                    month=month, league=LeagueFactory(name=f"League {month}")
                )
            )

        with self.assertNumQueries(7):
            self._get()
