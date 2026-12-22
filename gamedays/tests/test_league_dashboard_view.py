"""The league dashboard page: the league page skeleton and its tiles."""

import datetime
from unittest.mock import patch

from django.core.cache import cache, caches
from django.template.loader import render_to_string
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone, translation
from django.utils.html import strip_tags

from core.authz import Actor
from gameevents.service.vocabulary import TOUCHDOWN
from gamedays.constants import (
    LEAGUE_GAMEDAY_DETAIL,
    LEAGUE_GAMEDAY_LEAGUE_STATISTICS,
    LEAGUE_GAMEDAY_LIST_AND_YEAR_AND_LEAGUE,
    LEAGUE_SEASON_LIST,
)
from gamedays.models import Gameday, Gameinfo
from gamedays.service.league_dashboard import build_dashboard
from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    GameinfoFactory,
    GameresultFactory,
    LeagueFactory,
    SeasonFactory,
    TeamFactory,
    TeamLogFactory,
    UserFactory,
)
from liveticker.urls import gameday_ticker_url

# Spaces, parentheses and an underscore must all link and render.
LEAGUE = "Test_League (A)"
TODAY = datetime.date(2025, 6, 15)
YEAR = TODAY.year


@override_settings(LIVETICKER_V2_ENABLED=True, TIME_ZONE="Europe/Berlin")
class LeagueDashboardViewTest(TestCase):
    def setUp(self):
        caches["snapshot"].clear()
        self.addCleanup(caches["snapshot"].clear)
        now = timezone.make_aware(datetime.datetime(YEAR, 6, 15, 12, 0))
        patcher = patch("django.utils.timezone.now", return_value=now)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.season = SeasonFactory(name=str(YEAR))
        self.league = LeagueFactory(name=LEAGUE)
        self.home = TeamFactory(name="H", description="Home Wolves")
        self.away = TeamFactory(name="A", description="Away Bears")

    def _gameday(self, month=6, day=15, year=YEAR, **kwargs):
        return GamedayFactory(
            date=datetime.date(year, month, day),
            league=self.league,
            season=self.season,
            **kwargs,
        )

    def _game(self, gameday, status=Gameinfo.STATUS_COMPLETED, score=(14, 7)):
        gameinfo = GameinfoFactory(
            gameday=gameday, status=status, stage="Hauptrunde", standing="Gruppe 1"
        )
        for team, own, other, home in (
            (self.home, score[0], score[1], True),
            (self.away, score[1], score[0], False),
        ):
            GameresultFactory(
                gameinfo=gameinfo, team=team, fh=own, sh=0, pa=other, isHome=home
            )
        return gameinfo

    def _url(self, year=YEAR, league=LEAGUE):
        return reverse(
            LEAGUE_GAMEDAY_LIST_AND_YEAR_AND_LEAGUE,
            kwargs={"season": year, "league": league},
        )

    def _get(self, url=None, language="en"):
        # The middleware caches its own lookups; start cold so counts are exact.
        cache.clear()
        caches["snapshot"].clear()
        with translation.override(language):
            return self.client.get(url or self._url(), HTTP_ACCEPT_LANGUAGE=language)

    def _text(self, response):
        return " ".join(response.content.decode().split())

    def test_header_shows_league_dates_counts_and_season_drop_down(self):
        self._game(self._gameday(month=3, day=1))
        self._gameday(month=9, day=1)
        self._gameday(year=YEAR - 1)

        with self.assertNumQueries(20):
            response = self._get()

        assert response.status_code == 200
        self.assertTemplateUsed(response, "gamedays/league_dashboard.html")
        text = self._text(response)
        assert "March 1, 2025 – Sept. 1, 2025" in text
        assert "2 teams · 2 gamedays" in text
        self.assertContains(response, "container-fluid")
        self.assertContains(
            response, f'<option value="{self._url()}" selected>{YEAR}</option>'
        )
        self.assertContains(
            response, f'<option value="{self._url(YEAR - 1)}">{YEAR - 1}</option>'
        )

    def test_unknown_league_is_200_with_placeholders(self):
        with self.assertNumQueries(15):
            response = self._get(self._url(league="nope"))

        assert response.status_code == 200
        text = self._text(response)
        assert "– – –" in text
        assert "0 teams · 0 gamedays" in text
        assert "No gamedays yet." in text

    def test_og_title_names_season_and_league(self):
        self._gameday()

        with self.assertNumQueries(15):
            response = self._get()

        assert (
            f'<meta property="og:title" content=" {YEAR} {LEAGUE} gamedays '
            in self._text(response)
        )

    def test_upcoming_rows_link_to_the_gameday_with_game_count(self):
        gameday = self._gameday(month=9, day=19, name="Gameday 7", address="Ostfeld")
        self._game(gameday, status=Gameinfo.STATUS_PUBLISHED)

        with self.assertNumQueries(17):
            response = self._get()

        text = self._text(response)
        assert "Upcoming gamedays" in text
        assert "Gameday 7" in text
        assert "Ostfeld" in text
        assert "1 game" in text
        self.assertContains(response, reverse(LEAGUE_GAMEDAY_DETAIL, args=[gameday.pk]))

    def test_live_tile_replaces_upcoming_with_chip_and_scores(self):
        today = self._gameday(name="Live Day")
        self._game(today, status="1. Halbzeit", score=(18, 12))
        self._gameday(month=9, day=1, name="Later Day")

        with self.assertNumQueries(24):
            response = self._get()

        text = self._text(response)
        assert "Upcoming gamedays" not in text
        assert "Later Day" not in text
        assert "Live Day" in text
        plain = " ".join(strip_tags(response.content.decode()).split())
        assert "Field 1: Home Wolves 18 : 12 Away Bears" in plain
        self.assertContains(response, "gb gb--live")
        self.assertContains(response, "border-danger")
        content = response.content.decode().split("</header>", 1)[-1]
        assert content.count(f'href="{gameday_ticker_url(today)}"') == 1

    @override_settings(LIVETICKER_V2_ENABLED=False)
    def test_todays_gameday_keeps_its_place_without_a_ticker_status(self):
        today = self._gameday(name="Quiet Day")
        self._game(today, status="1. Halbzeit")

        with self.assertNumQueries(16):
            response = self._get()

        text = self._text(response)
        assert "Quiet Day" in text
        assert "Today" in text
        assert "Upcoming gamedays" not in text
        self.assertNotContains(response, "gb gb--")
        self.assertNotContains(response, "border-danger")
        self.assertContains(response, reverse(LEAGUE_GAMEDAY_DETAIL, args=[today.pk]))

    def test_finished_season_shows_a_note(self):
        self._gameday(month=3, day=1)

        with self.assertNumQueries(15):
            response = self._get()

        assert "No more gamedays this season." in self._text(response)

    def test_season_so_far_numbers(self):
        self._game(self._gameday(month=3, day=1))
        self._game(self._gameday(month=9, day=1), status=Gameinfo.STATUS_PUBLISHED)

        with self.assertNumQueries(20):
            response = self._get()

        text = " ".join(strip_tags(response.content.decode()).split())
        assert "1 / 2 gamedays played" in text
        assert "1 / 2 games finished" in text
        assert "Finals and relegation are not counted." in text

    def test_current_year_without_gamedays_redirects_to_the_latest_year(self):
        self._gameday(year=YEAR - 2)
        self._gameday(year=YEAR - 1)

        with self.assertNumQueries(8):
            response = self._get()

        assert (response.status_code, response.url) == (302, self._url(YEAR - 1))

    def test_an_older_year_without_gamedays_does_not_redirect(self):
        self._gameday(year=YEAR - 1)

        with self.assertNumQueries(10):
            response = self._get(self._url(YEAR - 3))

        assert response.status_code == 200

    def test_drafts_stay_hidden_from_visitors(self):
        self._gameday(month=9, day=1, name="Secret Day", status=Gameday.STATUS_DRAFT)

        with self.assertNumQueries(15):
            response = self._get()

        self.assertNotContains(response, "Secret Day")
        assert "0 gamedays" in self._text(response)

    def test_manage_seasons_button_is_for_admins(self):
        self._gameday()
        url = reverse(LEAGUE_SEASON_LIST)

        with self.assertNumQueries(15):
            visitor = self._get()
        self.client.force_login(UserFactory(is_staff=True))
        with self.assertNumQueries(18):
            staff = self._get()

        body = lambda response: response.content.decode().split("</header>", 1)[-1]
        assert f'href="{url}"' not in body(visitor)
        assert f'href="{url}"' in body(staff)

    def test_statistics_context_for_the_tiles(self):
        gameinfo = self._game(self._gameday())
        TeamLogFactory(
            gameinfo=gameinfo,
            team=self.home,
            player=7,
            event=TOUCHDOWN,
            value=6,
            sequence=1,
            half=1,
        )

        with self.assertNumQueries(20):
            response = self._get(self._url() + "?showAllGames=true")

        context = response.context
        assert context["dashboard"].league_name == LEAGUE
        assert context["statistics"].teams
        assert context["show_all"] is True
        assert context["has_statistics"] is True
        assert [t.team for t in context["top_scoring_teams"]] == [
            "Home Wolves",
            "Away Bears",
        ]
        assert [t.team for t in context["fewest_allowed_teams"]] == [
            "Home Wolves",
            "Away Bears",
        ]
        assert len(context["top_intercepting_teams"]) == 2
        assert [(r, p.label) for r, p in context["top_scorers"]] == [(1, "#7")]
        assert context["top_interceptors"] == []
        assert context["statistics_url"] == reverse(
            LEAGUE_GAMEDAY_LEAGUE_STATISTICS,
            kwargs={"season": YEAR, "league": LEAGUE},
        )

    def test_lists_are_cut_at_three_and_no_data_is_flagged(self):
        gameinfo = self._game(self._gameday(), status=Gameinfo.STATUS_PUBLISHED)
        with self.assertNumQueries(17):
            empty = self._get()
        for jersey in range(1, 6):
            TeamLogFactory(
                gameinfo=gameinfo,
                team=self.home,
                player=jersey,
                event=TOUCHDOWN,
                value=6,
                sequence=jersey,
                half=1,
            )
        with self.assertNumQueries(20):
            tied = self._get()

        assert empty.context["has_statistics"] is False
        assert empty.context["show_all"] is False
        assert len(tied.context["top_scorers"]) == 3

    def test_query_count_does_not_grow_with_more_gamedays(self):
        self._game(self._gameday(month=3, day=1))
        self._game(self._gameday(month=9, day=1))
        with self.assertNumQueries(20):
            self._get()

        for month in (4, 5, 10, 11):
            self._game(self._gameday(month=month, day=1))

        with self.assertNumQueries(20):
            self._get()

    def _render(self, language, dashboard):
        with translation.override(language):
            return render_to_string(
                "gamedays/league_dashboard.html",
                {
                    "dashboard": dashboard,
                    "selected_year": dashboard.year,
                    "years": dashboard.years,
                    "league_name": dashboard.league_name,
                    "season_url_name": LEAGUE_GAMEDAY_LIST_AND_YEAR_AND_LEAGUE,
                },
                request=RequestFactory().get("/"),
            )

    def test_page_is_translated(self):
        self._gameday(month=3, day=1)
        with self.assertNumQueries(7):
            dashboard = build_dashboard(LEAGUE, YEAR, Actor())

        with self.assertNumQueries(3):
            german = self._render("de", dashboard)
            english = self._render("en", dashboard)

        assert "Keine weiteren Spieltage in dieser Saison." in german
        assert "No more gamedays this season." in english
        assert "1. März 2025 – 1. März 2025" in german
        assert "0 Teams · 1 Spieltag" in " ".join(german.split())
        assert "0 teams · 1 gameday" in " ".join(english.split())
