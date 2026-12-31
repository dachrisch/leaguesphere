"""The statistics tiles of the league dashboard."""

import datetime
import re
from collections import Counter
from html.parser import HTMLParser

from django.core.cache import cache, caches
from django.test import TestCase
from django.urls import reverse
from django.utils import translation
from django.utils.html import strip_tags

from gameevents.service.vocabulary import INTERCEPTION, TOUCHDOWN
from gamedays.constants import (
    LEAGUE_GAMEDAY_LEAGUE_STATISTICS,
    LEAGUE_GAMEDAY_LIST_AND_YEAR_AND_LEAGUE,
)
from gamedays.models import Gameinfo
from gamedays.tests.setup_factories.request_caches import pin_liveticker_status_cache
from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    GameinfoFactory,
    GameresultFactory,
    LeagueFactory,
    PersonFactory,
    SeasonFactory,
    TeamFactory,
    TeamLogFactory,
)
from league_table.tests.setup_factories.factories_leaguetable import (
    LeagueSeasonConfigFactory,
)
from roster.models import Player, Playerlist, PlayerlistGameday

LEAGUE = "Test_League (A)"
# A past year: no gameday is ever "today" and nothing redirects.
YEAR = 2025

TEAM_PANES = ("team-stats-points", "team-stats-interceptions", "team-stats-allowed")
PLAYER_PANES = ("player-stats-scorers", "player-stats-interceptions")


class _ElementText(HTMLParser):
    """Collects the text inside the ``div`` with the given id."""

    def __init__(self, element_id):
        super().__init__()
        self.element_id = element_id
        self.depth = 0
        self.found = False
        self.text = []

    def handle_starttag(self, tag, attrs):
        if tag != "div":
            return
        if self.depth:
            self.depth += 1
        elif dict(attrs).get("id") == self.element_id:
            self.depth = 1
            self.found = True

    def handle_endtag(self, tag):
        if tag == "div" and self.depth:
            self.depth -= 1

    def handle_data(self, data):
        if self.depth:
            self.text.append(data)


class LeagueDashboardStatisticsTest(TestCase):
    def setUp(self):
        self.season = SeasonFactory(name=str(YEAR))
        self.league = LeagueFactory(name=LEAGUE)
        self.wolves = TeamFactory(name="W", description="Wolves")
        self.bears = TeamFactory(name="B", description="Bears")
        self.owls = TeamFactory(name="O", description="Owls")
        self.foxes = TeamFactory(name="F", description="Foxes")
        self.gameday = self._gameday()
        self.sequence = 0

    def _gameday(self, month=5):
        return GamedayFactory(
            date=datetime.date(YEAR, month, 1), league=self.league, season=self.season
        )

    def _game(self, home, away, score, gameday=None, status=Gameinfo.STATUS_COMPLETED):
        gameinfo = GameinfoFactory(
            gameday=gameday or self.gameday,
            status=status,
            stage="Hauptrunde",
            standing="Gruppe 1",
        )
        for team, own, other, is_home in (
            (home, score[0], score[1], True),
            (away, score[1], score[0], False),
        ):
            GameresultFactory(
                gameinfo=gameinfo,
                team=team,
                fh=own,
                sh=0,
                pa=other,
                isHome=is_home,
            )
        return gameinfo

    def _log(self, gameinfo, team, player, event, times=1):
        for _ in range(times):
            self.sequence += 1
            TeamLogFactory(
                gameinfo=gameinfo,
                team=team,
                player=player,
                event=event,
                value=6 if event == TOUCHDOWN else 1,
                sequence=self.sequence,
                half=1,
            )

    def _season(self):
        """Per game: Wolves 25, Bears 14, Owls 10, Foxes 3."""
        first = self._game(self.wolves, self.bears, (30, 14))
        self._game(self.wolves, self.owls, (20, 10))
        second = self._game(self.foxes, self.bears, (3, 14))
        self._log(first, self.wolves, 12, TOUCHDOWN, times=3)
        self._log(first, self.bears, 7, TOUCHDOWN, times=2)
        self._log(second, self.foxes, 81, TOUCHDOWN)
        self._log(second, self.foxes, 33, INTERCEPTION, times=2)
        self._log(first, self.bears, 4, INTERCEPTION)

    def _url(self, name=LEAGUE_GAMEDAY_LIST_AND_YEAR_AND_LEAGUE):
        return reverse(name, kwargs={"season": YEAR, "league": LEAGUE})

    def _get(self, language="en"):
        cache.clear()
        caches["snapshot"].clear()
        pin_liveticker_status_cache()
        with translation.override(language):
            response = self.client.get(self._url(), HTTP_ACCEPT_LANGUAGE=language)
        assert response.status_code == 200
        return response.content.decode()

    def _pane(self, html, pane_id):
        """The visible text of one tab pane."""
        parser = _ElementText(pane_id)
        parser.feed(html)
        assert parser.found, pane_id
        return " ".join(" ".join(parser.text).split())

    def test_team_lists_show_per_game_large_and_total_small(self):
        self._season()

        with self.assertNumQueries(20):
            html = self._get()

        points = self._pane(html, "team-stats-points")
        assert points == (
            "Most points scored 1 Wolves 25.0 per game 50 total "
            "2 Bears 14.0 per game 28 total 3 Owls 10.0 per game 10 total"
        )
        assert self._pane(html, "team-stats-allowed").startswith(
            "Fewest points allowed 1 Wolves 12.0 per game 24 total"
        )
        # Wolves and Owls intercepted nothing, so they are not listed.
        assert self._pane(html, "team-stats-interceptions") == (
            "Most interceptions 1 Foxes 2.0 per game 2 total "
            "2 Bears 0.5 per game 1 total"
        )
        assert re.search(r'class="[^"]*fs-4[^"]*">25\.0<', html)
        assert re.search(r'class="[^"]*small[^"]*">50 total<', html)

    def test_teams_rank_per_game_and_each_list_stops_at_three(self):
        # Wolves lead per game, Bears lead by total.
        wolves_game = self._game(self.wolves, self.owls, (30, 10))
        bears_games = [self._game(self.bears, self.foxes, (28, 3)) for _ in range(3)]
        self._log(wolves_game, self.wolves, 1, INTERCEPTION, times=2)
        self._log(wolves_game, self.owls, 2, INTERCEPTION)
        self._log(bears_games[0], self.bears, 3, INTERCEPTION, times=4)
        self._log(bears_games[0], self.foxes, 4, INTERCEPTION)

        with self.assertNumQueries(20):
            html = self._get()

        assert self._pane(html, "team-stats-points") == (
            "Most points scored 1 Wolves 30.0 per game 30 total "
            "2 Bears 28.0 per game 84 total 3 Owls 10.0 per game 10 total"
        )
        assert self._pane(html, "team-stats-interceptions") == (
            "Most interceptions 1 Wolves 2.0 per game 2 total "
            "2 Bears 1.3 per game 4 total 3 Owls 1.0 per game 1 total"
        )
        assert self._pane(html, "team-stats-allowed") == (
            "Fewest points allowed 1 Bears 3.0 per game 9 total "
            "2 Wolves 10.0 per game 10 total 3 Foxes 28.0 per game 84 total"
        )

    def test_player_lists_show_totals_only(self):
        self._season()

        with self.assertNumQueries(20):
            html = self._get()

        assert self._pane(html, "player-stats-scorers") == (
            "Top scorers 1 #12 Wolves 18 points 2 #7 Bears 12 points "
            "3 #81 Foxes 6 points"
        )
        assert self._pane(html, "player-stats-interceptions") == (
            "Most interceptions 1 #33 Foxes 2 Int. 2 #4 Bears 1 Int."
        )

    def _rostered_scorer(self, show_names):
        LeagueSeasonConfigFactory(
            league=self.league,
            season=self.season,
            show_player_names_in_season_statistics=show_names,
        )
        gameinfo = self._game(self.wolves, self.bears, (6, 0))
        self._log(gameinfo, self.wolves, 7, TOUCHDOWN)
        player = Player.objects.create(
            person=PersonFactory(first_name="Jane", last_name="Doe"), pass_number="1"
        )
        entry = Playerlist.objects.create(team=self.wolves, player=player)
        PlayerlistGameday.objects.create(
            playerlist=entry, gameday=self.gameday, gameday_jersey=7
        )

    def test_no_names_when_the_league_disables_them(self):
        self._rostered_scorer(show_names=False)

        with self.assertNumQueries(28):
            html = self._get()

        assert "Jane" not in html
        assert "#7" in self._pane(html, "player-stats-scorers")

    def test_names_when_the_league_allows_them(self):
        self._rostered_scorer(show_names=True)

        with self.assertNumQueries(29):
            html = self._get()

        assert "Jane Doe" in self._pane(html, "player-stats-scorers")

    def test_interceptions_list_says_so_when_nobody_intercepted(self):
        self._game(self.wolves, self.bears, (6, 0))

        with self.assertNumQueries(20):
            html = self._get()

        assert self._pane(html, "team-stats-interceptions") == (
            "Most interceptions No data yet."
        )

    def test_tied_teams_share_a_rank(self):
        self._game(self.wolves, self.owls, (20, 0))
        self._game(self.bears, self.foxes, (20, 0))

        with self.assertNumQueries(20):
            html = self._get()

        assert self._pane(html, "team-stats-points") == (
            "Most points scored 1 Bears 20.0 per game 20 total "
            "1 Wolves 20.0 per game 20 total 3 Foxes 0.0 per game 0 total"
        )

    def test_one_note_replaces_both_blocks_without_data(self):
        with self.assertNumQueries(15):
            html = self._get()

        note = "Statistics are available after the first games of the league."
        assert html.count(note) == 1
        for pane in TEAM_PANES + PLAYER_PANES:
            assert f'id="{pane}"' not in html
        assert self._url(LEAGUE_GAMEDAY_LEAGUE_STATISTICS) not in html

    def test_an_empty_list_says_so(self):
        running = self._game(
            self.wolves, self.bears, (6, 0), status=Gameinfo.STATUS_PUBLISHED
        )
        self._log(running, self.wolves, 7, TOUCHDOWN)

        with self.assertNumQueries(20):
            html = self._get()

        for pane in (*TEAM_PANES, "player-stats-interceptions"):
            assert self._pane(html, pane).endswith("No data yet.")

    def test_all_statistics_links_to_the_statistics_page(self):
        self._season()

        with self.assertNumQueries(20):
            html = self._get()

        url = self._url(LEAGUE_GAMEDAY_LEAGUE_STATISTICS)
        links = re.findall(
            rf'<a[^>]*href="{re.escape(url)}(#teams)?"[^>]*>(.*?)</a>', html, re.S
        )
        # The team block opens the team tab of the statistics page.
        assert [
            (anchor, " ".join(strip_tags(text).split())) for anchor, text in links
        ] == [("#teams", "All statistics"), ("", "All statistics")]

    def test_tabs_below_lg_and_all_lists_from_lg(self):
        self._season()

        with self.assertNumQueries(20):
            html = self._get()

        ids = Counter(re.findall(r'\sid="([^"]+)"', html))
        assert [i for i, count in ids.items() if count > 1] == []
        assert html.count('class="nav nav-tabs d-lg-none') == 2
        for pane in TEAM_PANES + PLAYER_PANES:
            assert f'data-bs-target="#{pane}"' in html
            assert f'aria-controls="{pane}"' in html
            assert f'aria-labelledby="{pane}-tab"' in html
            tag = re.search(rf'<div[^>]*\bid="{pane}"[^>]*>', html).group(0)
            assert "tab-pane" in tag and "d-lg-block" in tag
            assert "fade" not in tag
        for first in (TEAM_PANES[0], PLAYER_PANES[0]):
            tag = re.search(rf'<div[^>]*\bid="{first}"[^>]*>', html).group(0)
            assert " active" in tag

    def test_tiles_are_translated(self):
        self._season()

        with self.assertNumQueries(20):
            html = self._get("de")

        assert "Meiste Punkte erzielt" in html
        assert "Alle Statistiken" in html
        assert self._pane(html, "team-stats-points").endswith(
            "10,0 pro Spiel 10 gesamt"
        )
        assert "18 Punkte" in self._pane(html, "player-stats-scorers")

    def test_query_count_does_not_grow_with_more_games(self):
        self._season()
        with self.assertNumQueries(20):
            self._get()

        for month in (6, 7, 8):
            gameinfo = self._game(
                self.wolves, self.owls, (12, 6), gameday=self._gameday(month)
            )
            self._log(gameinfo, self.owls, month, INTERCEPTION)

        with self.assertNumQueries(20):
            self._get()
