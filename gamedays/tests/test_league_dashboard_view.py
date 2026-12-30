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
    LEAGUE_GAMEDAY_LIST_AND_YEAR,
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

        with self.assertNumQueries(21):
            response = self._get()

        assert response.status_code == 200
        self.assertTemplateUsed(response, "gamedays/league_dashboard.html")
        text = self._text(response)
        assert "March 1, 2025 – Sept. 1, 2025" in text
        assert "2 teams · 2 gamedays" in text
        self.assertContains(response, "container-fluid")
        self.assertContains(
            response,
            f'<a class="dropdown-item active" href="{self._url()}" '
            f'aria-current="page">{YEAR}</a>',
            html=True,
        )
        self.assertContains(
            response,
            f'<a class="dropdown-item" href="{self._url(YEAR - 1)}">{YEAR - 1}</a>',
            html=True,
        )

    def test_unknown_league_is_200_with_placeholders(self):
        with self.assertNumQueries(16):
            response = self._get(self._url(league="nope"))

        assert response.status_code == 200
        text = self._text(response)
        assert "– – –" in text
        assert "0 teams · 0 gamedays" in text
        assert "No gamedays yet." in text

    def test_league_without_gamedays_in_the_year_stays_selected_in_the_drop_down(
        self,
    ):
        # The league has gamedays this year, none in the older year.
        self._gameday()

        with self.assertNumQueries(12):
            response = self._get(self._url(year=YEAR - 1))

        assert response.status_code == 200
        assert list(response.context["leagues"]) == [LEAGUE]
        # The league-wide calendar feed keeps its menu in the empty year.
        assert response.context["dashboard"].calendar_url
        # The filter is not dropped: the button names and the menu lists it.
        self.assertContains(response, "League: Test_League (A)")
        self.assertContains(response, f'href="{self._url(YEAR - 1)}"')

    def test_og_title_names_season_and_league(self):
        self._gameday()

        with self.assertNumQueries(16):
            response = self._get()

        assert (
            f'<meta property="og:title" content=" {YEAR} {LEAGUE} gamedays '
            in self._text(response)
        )

    def test_upcoming_rows_link_to_the_gameday_with_game_count(self):
        gameday = self._gameday(month=9, day=19, name="Gameday 7", address="Ostfeld")
        self._game(gameday, status=Gameinfo.STATUS_PUBLISHED)

        with self.assertNumQueries(18):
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

        with self.assertNumQueries(25):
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

    def test_two_gamedays_live_at_once_both_show_their_scores(self):
        first = self._gameday(name="Live North")
        self._game(first, status="1. Halbzeit", score=(18, 12))
        second = self._gameday(name="Live South")
        self._game(second, status="2. Halbzeit", score=(6, 0))

        with self.assertNumQueries(28):
            response = self._get()

        plain = " ".join(strip_tags(response.content.decode()).split())
        assert "Live North" in plain
        assert "Live South" in plain
        assert "Field 1: Home Wolves 18 : 12 Away Bears" in plain
        assert "Field 1: Home Wolves 6 : 0 Away Bears" in plain
        assert response.content.decode().count("gb gb--live") == 2
        # Each gameday shows its own game, not the other one's.
        assert {
            row.name: [game["home"]["score"] for game in row.running]
            for row in response.context["dashboard"].today
        } == {"Live North": [18], "Live South": [6]}

    @override_settings(SITEMAP_DOMAIN="example.com")
    def test_header_offers_the_league_calendar_subscription(self):
        gameday = self._gameday(month=9, day=1)

        with self.assertNumQueries(16):
            response = self._get()

        feed = f"/liveticker/calendar/league/{gameday.league_id}.ics"
        self.assertContains(response, f'href="webcal://example.com{feed}"')
        self.assertContains(response, f'data-calendar-url="https://example.com{feed}"')
        self.assertContains(response, "Google Calendar on a computer")
        self.assertContains(response, "Subscribe in calendar")
        self.assertContains(response, "Copy link")

    def test_unknown_league_has_no_calendar_subscription(self):
        with self.assertNumQueries(16):
            response = self._get(self._url(league="nope"))

        assert "webcal:" not in response.content.decode()

    def test_a_running_game_without_results_has_no_score_line(self):
        today = self._gameday(name="Live Day")
        GameinfoFactory(gameday=today, status="1. Halbzeit", field=1)

        with self.assertNumQueries(22):
            response = self._get()

        plain = " ".join(strip_tags(response.content.decode()).split())
        assert "Live Day" in plain
        assert "Field 1:" not in plain
        assert "None" not in plain
        self.assertContains(response, "gb gb--live")

    def test_a_running_game_with_one_team_and_no_score_shows_placeholders(self):
        today = self._gameday(name="Live Day")
        gameinfo = GameinfoFactory(gameday=today, status="1. Halbzeit", field=1)
        GameresultFactory(
            gameinfo=gameinfo, team=self.home, fh=None, sh=None, pa=None, isHome=True
        )

        with self.assertNumQueries(25):
            response = self._get()

        plain = " ".join(strip_tags(response.content.decode()).split())
        assert "Field 1: Home Wolves – : – –" in plain
        assert "None" not in plain

    @override_settings(LIVETICKER_V2_ENABLED=False)
    def test_todays_gameday_keeps_its_place_without_a_ticker_status(self):
        today = self._gameday(name="Quiet Day")
        self._game(today, status="1. Halbzeit")

        with self.assertNumQueries(17):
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

        with self.assertNumQueries(16):
            response = self._get()

        assert "No more gamedays this season." in self._text(response)

    def test_season_so_far_numbers(self):
        self._game(self._gameday(month=3, day=1))
        self._game(self._gameday(month=9, day=1), status=Gameinfo.STATUS_PUBLISHED)

        with self.assertNumQueries(21):
            response = self._get()

        text = " ".join(strip_tags(response.content.decode()).split())
        assert "1 / 2 gamedays played" in text
        assert "1 / 2 games finished" in text
        assert "Finals and relegation are not counted." in text

    def test_current_year_without_gamedays_redirects_to_the_latest_year(self):
        self._gameday(year=YEAR - 2)
        self._gameday(year=YEAR - 1)

        with self.assertNumQueries(10):
            response = self._get()

        assert (response.status_code, response.url) == (302, self._url(YEAR - 1))

    def test_redirect_keeps_the_query_string(self):
        self._gameday(year=YEAR - 1)

        with self.assertNumQueries(10):
            response = self._get(self._url() + "?showAllGames=true")

        assert response.url == self._url(YEAR - 1) + "?showAllGames=true"

    def test_redirect_drops_everything_the_dashboard_does_not_read(self):
        self._gameday(year=YEAR - 1)

        with self.assertNumQueries(10):
            response = self._get(
                self._url() + "?next=//evil.example&showAllGames=%2F%2Fevil.example"
            )

        assert response.url == self._url(YEAR - 1)

    def test_a_draft_only_current_year_redirects_visitors(self):
        self._gameday(month=9, day=1, status=Gameday.STATUS_DRAFT)
        self._gameday(year=YEAR - 1)

        with self.assertNumQueries(10):
            response = self._get()

        assert (response.status_code, response.url) == (302, self._url(YEAR - 1))

    def test_league_drop_down_lists_the_leagues_with_visible_gamedays(self):
        self._gameday()
        for name, year, status in (
            ("Other League", YEAR, Gameday.STATUS_PUBLISHED),
            ("Draft League", YEAR, Gameday.STATUS_DRAFT),
            ("Last Year League", YEAR - 1, Gameday.STATUS_PUBLISHED),
        ):
            GamedayFactory(
                date=datetime.date(year, 5, 1),
                league=LeagueFactory(name=name),
                season=self.season,
                status=status,
            )

        with self.assertNumQueries(16):
            response = self._get()

        assert list(response.context["leagues"]) == ["Other League", LEAGUE]
        self.assertContains(response, f"League: {LEAGUE}")
        self.assertContains(response, f'href="{self._url(league="Other League")}"')
        self.assertContains(
            response,
            reverse(LEAGUE_GAMEDAY_LIST_AND_YEAR, kwargs={"season": YEAR}),
        )
        self.assertNotContains(response, "Draft League")
        self.assertNotContains(response, "Last Year League")

    def test_a_year_outside_the_calendar_is_200(self):
        with self.assertNumQueries(8):
            response = self._get(self._url(year=99999))

        assert response.status_code == 200
        # league_names returns nothing for that year; the URL's league stays.
        assert list(response.context["leagues"]) == [LEAGUE]

    def test_an_older_year_without_gamedays_does_not_redirect(self):
        self._gameday(year=YEAR - 1)

        with self.assertNumQueries(12):
            response = self._get(self._url(YEAR - 3))

        assert response.status_code == 200

    def test_drafts_stay_hidden_from_visitors(self):
        self._gameday(month=9, day=1, name="Secret Day", status=Gameday.STATUS_DRAFT)

        with self.assertNumQueries(19):
            response = self._get()

        self.assertNotContains(response, "Secret Day")
        assert "0 gamedays" in self._text(response)

    def test_a_draft_of_today_stays_out_of_the_today_tile(self):
        draft = self._gameday(name="Secret Today", status=Gameday.STATUS_DRAFT)
        self._game(draft, status="1. Halbzeit")

        with self.assertNumQueries(19):
            response = self._get()

        self.assertNotContains(response, "Secret Today")
        assert response.context["dashboard"].today == []

    def test_the_league_drop_down_marks_the_current_league_for_screen_readers(self):
        self._gameday()

        with self.assertNumQueries(16):
            response = self._get()

        self.assertContains(
            response,
            f'<a class="dropdown-item active" href="{self._url()}" '
            f'aria-current="page">{LEAGUE} <span aria-hidden="true">✓</span></a>',
            html=True,
        )

    def test_manage_seasons_button_is_for_admins(self):
        self._gameday()
        url = reverse(LEAGUE_SEASON_LIST)
        reports_url = reverse(
            "matchreport-gameday-list-and-year-and-league",
            kwargs={"season": YEAR, "league": LEAGUE},
        )

        with self.assertNumQueries(16):
            visitor = self._get()
        self.client.force_login(UserFactory(is_staff=True))
        with self.assertNumQueries(19):
            staff = self._get()

        body = lambda response: response.content.decode().split("</header>", 1)[-1]
        self.assertContains(staff, '<i class="bi bi-calendar3" aria-hidden="true">')
        assert f'href="{url}"' not in body(visitor)
        assert f'href="{url}"' in body(staff)
        assert f'href="{reports_url}"' in body(staff)
        assert "Reports" not in body(visitor)
        staff_body = body(staff)
        assert (
            staff_body.index("Seasons")
            < staff_body.index("Reports")
            < staff_body.index("League:")
        )

    @override_settings(AUTHZ_CONTEXT=True)
    # query-assertion-exempt: reports button permission and league-context switch outcome; page budgets are pinned above
    def test_reports_button_switches_league_context_for_a_league_admin(self):
        from access.models import SYSTEM, Grant
        from access.service.rollout import set_rollout

        self._gameday()
        set_rollout(league="all", area="all", mode="on")
        user = UserFactory(username="league_admin_reports")
        Grant.objects.grant(user, preset="LEAGUE_ADMIN", league=self.league, by=SYSTEM)
        self.client.force_login(user)

        response = self._get()

        reports_url = reverse(
            "matchreport-gameday-list-and-year-and-league",
            kwargs={"season": YEAR, "league": LEAGUE},
        )
        body = response.content.decode().split("</header>", 1)[-1]
        assert 'action="/access/switch-league/"' in body
        assert f'name="league" type="hidden" value="{self.league.slug}"' in body
        assert f'name="next" type="hidden" value="{reports_url}"' in body
        assert f'href="{reports_url}"' not in body

    # query-assertion-exempt: unknown-league reports outcome; page budgets are pinned in the dashboard view tests
    def test_logged_in_unknown_league_has_no_reports_button(self):
        self.client.force_login(UserFactory(username="unknown_league_reader"))

        response = self._get(self._url(league="nope"))

        assert response.status_code == 200
        assert "Reports" not in response.content.decode()

    @override_settings(AUTHZ_CONTEXT=True)
    # query-assertion-exempt: reports button hidden outcome; page budgets are pinned in test_header_shows_league_dates_counts_and_season_drop_down
    def test_reports_button_requires_matchreport_permission(self):
        from access.service.rollout import set_rollout

        self._gameday()
        set_rollout(league="all", area="all", mode="on")
        self.client.force_login(UserFactory(username="no_report_rights"))

        response = self._get()

        assert "Reports" not in response.content.decode()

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

        with self.assertNumQueries(21):
            response = self._get(self._url() + "?showAllGames=true")

        context = response.context
        assert context["dashboard"].league_name == LEAGUE
        assert context["statistics"].teams
        assert context["show_all"] is True
        assert context["has_statistics"] is True
        assert [(r, t.team) for r, t in context["top_scoring_teams"]] == [
            (1, "Home Wolves"),
            (2, "Away Bears"),
        ]
        assert [(r, t.team) for r, t in context["fewest_allowed_teams"]] == [
            (1, "Home Wolves"),
            (2, "Away Bears"),
        ]
        assert context["top_intercepting_teams"] == []
        assert [(r, p.label) for r, p in context["top_scorers"]] == [(1, "#7")]
        assert context["top_interceptors"] == []
        assert context["statistics_url"] == reverse(
            LEAGUE_GAMEDAY_LEAGUE_STATISTICS,
            kwargs={"season": YEAR, "league": LEAGUE},
        )

    def test_lists_are_cut_at_three_and_no_data_is_flagged(self):
        gameinfo = self._game(self._gameday(), status=Gameinfo.STATUS_PUBLISHED)
        with self.assertNumQueries(18):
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
        with self.assertNumQueries(21):
            tied = self._get()

        assert empty.context["has_statistics"] is False
        assert empty.context["show_all"] is False
        assert len(tied.context["top_scorers"]) == 3

    def test_query_count_does_not_grow_with_more_gamedays(self):
        self._game(self._gameday(month=3, day=1))
        self._game(self._gameday(month=9, day=1))
        with self.assertNumQueries(21):
            self._get()

        for month in (4, 5, 10, 11):
            self._game(self._gameday(month=month, day=1))

        with self.assertNumQueries(21):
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
