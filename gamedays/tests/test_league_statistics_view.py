"""The league statistics page."""

import datetime
import re

from django.core.cache import cache
from django.template.loader import render_to_string
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import translation

from gameevents.service.vocabulary import (
    INTERCEPTION,
    PAT1,
    PAT2,
    SAFETY_2,
    TOUCHDOWN,
)
from gamedays.constants import (
    LEAGUE_GAMEDAY_LEAGUE_STATISTICS,
    LEAGUE_GAMEDAY_LIST_AND_YEAR,
    LEAGUE_GAMEDAY_LIST_AND_YEAR_AND_LEAGUE,
)
from gamedays.models import Gameday, Gameinfo
from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    GameinfoFactory,
    GameresultFactory,
    LeagueFactory,
    PersonFactory,
    SeasonFactory,
    TeamFactory,
    TeamLogFactory,
    UserFactory,
)
from league_table.tests.setup_factories.factories_leaguetable import (
    LeagueSeasonConfigFactory,
)
from roster.models import Player, Playerlist, PlayerlistGameday

LEAGUE = "Test_League (A)"
YEAR = 2025
NOT_AVAILABLE = "Statistics are available after the first games of the league."
TABS = ("points", "touchdowns", "extra-points", "interceptions", "safeties")


class LeagueStatisticsViewTest(TestCase):
    def setUp(self):
        self.season = SeasonFactory(name=str(YEAR))
        self.league = LeagueFactory(name=LEAGUE)
        self.home = TeamFactory(name="H", description="Home Team")
        self.away = TeamFactory(name="A", description="Away Team")

    def _gameday(self, year=YEAR, **kwargs):
        return GamedayFactory(
            date=datetime.date(year, 5, 1),
            season=self.season,
            league=self.league,
            **kwargs,
        )

    def _game(self, gameday, score=(14, 7)):
        gameinfo = GameinfoFactory(
            gameday=gameday,
            status=Gameinfo.STATUS_COMPLETED,
            stage="Hauptrunde",
            standing="Gruppe 1",
        )
        for team, own, other in (
            (self.home, score[0], score[1]),
            (self.away, score[1], score[0]),
        ):
            GameresultFactory(gameinfo=gameinfo, team=team, fh=own, sh=0, pa=other)
        return gameinfo

    def _log(self, gameinfo, event, player=7, value=1):
        TeamLogFactory(
            gameinfo=gameinfo,
            team=self.home,
            player=player,
            event=event,
            value=value,
            sequence=1,
            half=1,
        )

    def _url(self, year=YEAR):
        return reverse(
            LEAGUE_GAMEDAY_LEAGUE_STATISTICS,
            kwargs={"season": year, "league": LEAGUE},
        )

    def _get(self, year=YEAR):
        # The middleware caches its own lookups; start cold so counts are exact.
        cache.clear()
        with translation.override("en"):
            response = self.client.get(self._url(year), HTTP_ACCEPT_LANGUAGE="en")
        assert response.status_code == 200
        return response

    def test_renders_all_player_tabs_and_the_team_table(self):
        gameinfo = self._game(self._gameday(), score=(15, 7))
        for event, value in (
            (TOUCHDOWN, 6),
            (PAT1, 1),
            (PAT2, 2),
            (INTERCEPTION, 0),
            (SAFETY_2, 2),
        ):
            self._log(gameinfo, event, value=value)

        with self.assertNumQueries(11):
            response = self._get()

        for tab in TABS:
            self.assertContains(response, f'id="players-{tab}"')
        self.assertContains(response, 'id="teams"')
        self.assertContains(response, "nav nav-tabs", count=2)
        self.assertNotContains(response, NOT_AVAILABLE)
        self.assertContains(response, "container-fluid")
        points, touchdowns, extra, interceptions, safeties = response.context[
            "player_tabs"
        ]
        assert [c.value for c in points.rows[0].cells] == [11, 1, 2, 1, 1, 1]
        assert [c.value for c in touchdowns.rows[0].cells] == [1]
        assert extra.columns[0].attr == "extra_points"
        assert [c.value for c in extra.rows[0].cells] == [2, 1, 1]
        assert [c.value for c in interceptions.rows[0].cells] == [1]
        assert [c.value for c in safeties.rows[0].cells] == [1]

    def test_players_are_cut_at_the_configured_top_n(self):
        gameinfo = self._game(self._gameday())
        for player, times in ((1, 2), (2, 1)):
            for _ in range(times):
                self._log(gameinfo, TOUCHDOWN, player=player, value=6)
                self._log(gameinfo, PAT1, player=player, value=1)
                self._log(gameinfo, PAT2, player=player, value=2)
                self._log(gameinfo, INTERCEPTION, player=player, value=0)
                self._log(gameinfo, SAFETY_2, player=player, value=2)
        LeagueSeasonConfigFactory(
            league=self.league,
            season=self.season,
            top_n_players_in_season_statistics=1,
        )

        with self.assertNumQueries(11):
            response = self._get()

        # The top N applies to every player tab, not only to points.
        for tab in response.context["player_tabs"]:
            assert [(row.rank, row.player.label) for row in tab.rows] == [
                (1, "#1")
            ], tab.key

    def test_team_row_shows_points_per_game_and_allowed(self):
        gameday = self._gameday()
        first = self._game(gameday, score=(14, 7))
        self._game(gameday, score=(21, 30))
        # A different number in every column, so that none can swap unnoticed.
        for event, count in (
            (TOUCHDOWN, 3),
            (PAT1, 4),
            (PAT2, 5),
            (INTERCEPTION, 6),
            (SAFETY_2, 8),
        ):
            for _ in range(count):
                self._log(first, event)

        with self.assertNumQueries(11):
            response = self._get()

        assert [team.team for team in response.context["teams"]] == [
            "Away Team",
            "Home Team",
        ]
        content = " ".join(response.content.decode().split())
        row = content[content.index(">Home Team</th>") :]
        row = row[: row.index("</tr>")]
        cells = [
            " ".join(re.sub(r"<[^>]+>", " ", cell).split())
            for cell in re.findall(r"<td[^>]*>(.*?)</td>", row)
        ]
        assert cells == [
            "2",
            "35 &Oslash; 17.5",
            "17.5",
            "3",
            "4",
            "5",
            "6",
            "8",
            "37",
        ]

    def test_no_logs_gives_notes_for_players_and_teams_still_listed(self):
        self._game(self._gameday())

        with self.assertNumQueries(11):
            response = self._get()

        self.assertContains(response, NOT_AVAILABLE, count=len(TABS))
        self.assertContains(response, "Home Team")

    def test_league_without_games_is_200(self):
        with self.assertNumQueries(10):
            response = self._get()

        self.assertContains(response, NOT_AVAILABLE, count=len(TABS) + 1)

    def test_names_are_absent_unless_the_league_allows_them(self):
        gameday = self._gameday()
        self._log(self._game(gameday), TOUCHDOWN, value=6)
        player = Player.objects.create(
            person=PersonFactory(first_name="Jane", last_name="Doe"),
            pass_number="1",
        )
        PlayerlistGameday.objects.create(
            playerlist=Playerlist.objects.create(team=self.home, player=player),
            gameday=gameday,
            gameday_jersey=7,
        )
        config = LeagueSeasonConfigFactory(league=self.league, season=self.season)

        with self.assertNumQueries(11):
            hidden = self._get()
        config.show_player_names_in_season_statistics = True
        config.save()
        with self.assertNumQueries(12):
            shown = self._get()

        self.assertNotContains(hidden, "Jane")
        self.assertContains(hidden, "#7")
        self.assertContains(hidden, "jersey number")
        self.assertContains(shown, "Jane Doe")

    def test_drafts_are_excluded(self):
        self._game(self._gameday(status=Gameday.STATUS_DRAFT))
        self._game(self._gameday(year=YEAR - 1))

        with self.assertNumQueries(10):
            response = self._get()

        self.assertNotContains(response, "Home Team")
        assert response.context["years"] == [YEAR - 1]

    def test_staff_see_the_numbers_of_a_draft(self):
        self._game(self._gameday(status=Gameday.STATUS_DRAFT))
        self.client.force_login(UserFactory(is_staff=True))

        with self.assertNumQueries(14):
            response = self._get()

        self.assertContains(response, "Home Team")
        assert response.context["years"] == [YEAR]

    def _entry(self, year):
        return f'<a class="dropdown-item" href="{self._url(year)}">{year}</a>'

    def _active(self, year):
        return (
            f'<a class="dropdown-item active" href="{self._url(year)}" '
            f'aria-current="page">{year}</a>'
        )

    def test_season_drop_down_and_back_link(self):
        self._game(self._gameday(year=YEAR - 1))
        self._game(self._gameday())

        with self.assertNumQueries(11):
            response = self._get()

        self.assertContains(response, self._active(YEAR), html=True)
        self.assertContains(response, self._entry(YEAR - 1), html=True)
        self.assertNotContains(response, "onchange")
        self.assertContains(
            response,
            reverse(
                LEAGUE_GAMEDAY_LIST_AND_YEAR_AND_LEAGUE,
                kwargs={"season": YEAR, "league": LEAGUE},
            ),
        )

    def test_a_year_without_gamedays_stays_selected(self):
        self._game(self._gameday(year=YEAR - 1))

        with self.assertNumQueries(10):
            response = self._get()

        self.assertContains(response, self._active(YEAR), html=True)

    def test_query_count_does_not_grow_with_gamedays_and_players(self):
        for year_round in range(3):
            gameinfo = self._game(self._gameday())
            self._log(gameinfo, TOUCHDOWN, player=year_round, value=6)

        with self.assertNumQueries(11):
            response = self._get()

        assert len(response.context["player_tabs"][0].rows) == 3

    def test_team_names_are_escaped(self):
        self.home.description = "<script>alert(1)</script>"
        self.home.save()
        self._log(self._game(self._gameday()), TOUCHDOWN, value=6)

        with self.assertNumQueries(11):
            response = self._get()

        self.assertNotContains(response, "<script>alert(1)</script>")
        self.assertContains(response, "&lt;script&gt;alert(1)&lt;/script&gt;")

    def test_a_year_no_calendar_has_is_an_empty_page(self):
        for year in (0, 10000):
            with self.subTest(year=year):
                with self.assertNumQueries(5):
                    response = self._get(year=year)

                self.assertContains(response, NOT_AVAILABLE, count=len(TABS) + 1)


class SeasonSelectPartialTest(SimpleTestCase):
    def _hrefs(self, **context):
        html = render_to_string(
            "gamedays/partials/season_select.html",
            {"selected_year": 2025, "years": [2025, 2024], **context},
        )
        return re.findall(r'href="([^"]*)"', html)

    def test_links_keep_the_league(self):
        hrefs = self._hrefs(
            season_url_name=LEAGUE_GAMEDAY_LEAGUE_STATISTICS, league_name=LEAGUE
        )

        assert hrefs == [
            reverse(
                LEAGUE_GAMEDAY_LEAGUE_STATISTICS,
                kwargs={"season": year, "league": LEAGUE},
            )
            for year in (2025, 2024)
        ]

    def test_links_without_a_league(self):
        hrefs = self._hrefs(season_url_name=LEAGUE_GAMEDAY_LIST_AND_YEAR)

        assert hrefs == [
            reverse(LEAGUE_GAMEDAY_LIST_AND_YEAR, kwargs={"season": year})
            for year in (2025, 2024)
        ]
