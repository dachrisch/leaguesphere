"""The standings and teams tiles of the league dashboard."""

import datetime
import re
from unittest.mock import patch

from django.core.cache import cache, caches
from django.template.loader import render_to_string
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone, translation
from django.utils.html import strip_tags

from gamedays.constants import LEAGUE_GAMEDAY_LIST_AND_YEAR_AND_LEAGUE
from gamedays.models import Gameinfo
from gamedays.service.league_dashboard import Group, TeamChip
from gamedays.tests.setup_factories.request_caches import pin_liveticker_status_cache
from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    GameinfoFactory,
    GameresultFactory,
    LeagueFactory,
    SeasonFactory,
    SeasonLeagueTeamFactory,
    TeamFactory,
)
from league_table.models import LeagueRulesetTieBreak
from league_table.tests.setup_factories.factories_leaguetable import (
    LeagueSeasonConfigFactory,
    TieBreakStepFactory,
)

LEAGUE = "Test_League (A)"
TODAY = datetime.date(2025, 6, 15)
YEAR = TODAY.year
TABLE_URL = "league-table-overall-table-by-slug-and-table"


class StandingsAndTeamsPageTest(TestCase):
    def setUp(self):
        now = timezone.make_aware(datetime.datetime(YEAR, 6, 15, 12, 0))
        patcher = patch("django.utils.timezone.now", return_value=now)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.season = SeasonFactory(name=str(YEAR), slug=str(YEAR))
        self.league = LeagueFactory(name=LEAGUE, slug="test-league")
        self.gameday = GamedayFactory(
            date=datetime.date(YEAR, 3, 1), league=self.league, season=self.season
        )

    def _team(self, name):
        return TeamFactory(name=name, description=name)

    def _game(self, home, away, standing="Gruppe 1", score=(14, 7)):
        gameinfo = GameinfoFactory(
            gameday=self.gameday,
            status=Gameinfo.STATUS_COMPLETED,
            stage="Hauptrunde",
            standing=standing,
        )
        for team, own, other, is_home in (
            (home, score[0], score[1], True),
            (away, score[1], score[0], False),
        ):
            GameresultFactory(
                gameinfo=gameinfo, team=team, fh=own, sh=0, pa=other, isHome=is_home
            )

    def _config(self, *teams):
        config = LeagueSeasonConfigFactory(league=self.league, season=self.season)
        config.leagues_for_league_points.add(self.league)
        for order, key in enumerate(("win_quotient", "name_ascending"), start=1):
            LeagueRulesetTieBreak.objects.get_or_create(
                ruleset=config.ruleset,
                step=TieBreakStepFactory(key=key),
                defaults={
                    "order": order,
                    "sort_order": "ascending" if order == 2 else "descending",
                },
            )
        # The ranking reads the league's assigned teams.
        SeasonLeagueTeamFactory(season=self.season, league=self.league, teams=teams)
        return config

    def _get(self):
        # The middleware caches its own lookups; start cold so counts are exact.
        cache.clear()
        caches["snapshot"].clear()
        pin_liveticker_status_cache()
        url = reverse(
            LEAGUE_GAMEDAY_LIST_AND_YEAR_AND_LEAGUE,
            kwargs={"season": YEAR, "league": LEAGUE},
        )
        with translation.override("en"):
            return self.client.get(url, HTTP_ACCEPT_LANGUAGE="en")

    def _table_url(self):
        return reverse(TABLE_URL, kwargs={"league": "test-league", "season": str(YEAR)})

    def _tile(self, response, tile):
        match = re.search(
            rf'<div class="card h-100" data-tile="{tile}">.*?<!-- /{tile} -->',
            response.content.decode(),
            re.DOTALL,
        )
        return match.group(0) if match else ""

    def _rows(self, html):
        return [
            " ".join(strip_tags(row).split())
            for row in re.findall(r"<tr[^>]*>(.*?)</tr>", html, re.DOTALL)
        ]

    def test_one_group_is_a_table_without_tabs(self):
        wolves, bears = self._team("Wolves"), self._team("Bears")
        self._config(wolves, bears)
        self._game(wolves, bears, score=(21, 7))

        with self.assertNumQueries(31):
            response = self._get()

        tile = self._tile(response, "standings")
        assert "row-cols-lg-2" in self._tile(response, "teams")
        assert "nav-tabs" not in tile
        assert self._rows(tile) == [
            "# Team Pld W L Diff Pct",
            "1 Wolves 1 1 0 +14 1.000",
            "2 Bears 1 0 1 -14 0.000",
        ]
        assert f'href="{self._table_url()}"' in tile

    def test_an_unplayed_team_does_not_turn_the_difference_into_a_decimal(self):
        wolves, bears, owls = map(self._team, ("Wolves", "Bears", "Owls"))
        self._config(wolves, bears, owls)
        self._game(wolves, bears, score=(21, 7))

        with self.assertNumQueries(31):
            response = self._get()

        assert self._rows(self._tile(response, "standings"))[1:] == [
            "1 Wolves 1 1 0 +14 1.000",
            "2 Bears 1 0 1 -14 0.000",
        ]

    def test_tied_teams_share_the_rank_of_the_full_table(self):
        wolves, bears = self._team("Wolves"), self._team("Bears")
        self._config(wolves, bears)
        self._game(wolves, bears, score=(7, 7))

        with self.assertNumQueries(31):
            response = self._get()

        ranks = [
            row.split()[0] for row in self._rows(self._tile(response, "standings"))[1:]
        ]
        assert ranks == ["1", "1"]

    def test_several_groups_are_bootstrap_tabs(self):
        teams = [self._team(name) for name in ("A1", "A2", "B1", "B2", "C1", "C2")]
        self._config(*teams)
        for number, (home, away) in enumerate(zip(teams[::2], teams[1::2]), start=1):
            self._game(home, away, standing=f"Gruppe {number}")

        with self.assertNumQueries(31):
            response = self._get()

        tile = self._tile(response, "standings")
        assert "nav nav-tabs" in tile
        targets = re.findall(r'data-bs-target="#([\w-]+)"', tile)
        panes = re.findall(r'class="tab-pane[^"]*" id="([\w-]+)"', tile)
        assert targets == panes
        assert len(set(targets)) == 3
        for number in (1, 2, 3):
            assert re.search(rf">\s*Gruppe {number}\s*</button>", tile)
        assert tile.count("nav-link active") == 1
        assert tile.count("show active") == 1
        contents = tile.split('class="tab-pane')[1:]
        for number, content in enumerate(contents, start=1):
            letter = "ABC"[number - 1]
            assert self._rows(content) == [
                "# Team Pld W L Diff Pct",
                f"1 {letter}1 1 1 0 +7 1.000",
                f"2 {letter}2 1 0 1 -7 0.000",
            ]
        assert len(contents) == 3

    def test_without_a_config_there_is_no_standings_tile(self):
        self._game(self._team("Wolves"), self._team("Bears"))

        with self.assertNumQueries(20):
            response = self._get()

        assert self._tile(response, "standings") == ""
        self.assertNotContains(response, TABLE_URL)
        self.assertNotContains(response, "/leaguetable/")
        teams = self._tile(response, "teams")
        assert "Wolves" in teams and "Bears" in teams
        # Without a table the teams have the full width.
        assert "row-cols-lg-6" in teams

    def test_team_names_are_escaped(self):
        evil, bears = self._team('<b>"Evil"</b>'), self._team("Bears")
        self._config(evil, bears)
        self._game(evil, bears)

        with self.assertNumQueries(31):
            response = self._get()

        self.assertNotContains(response, "<b>")
        escaped = "&lt;b&gt;&quot;Evil&quot;&lt;/b&gt;"
        assert escaped in self._tile(response, "standings")
        assert escaped in self._tile(response, "teams")

    def test_teams_tile_shows_logo_or_initials(self):
        wolves = self._team("Wild Wolves")
        wolves.logo = "teammanager/logos/wolves.png"
        wolves.save()
        self._game(wolves, self._team("Brave Bears"))

        with self.assertNumQueries(20):
            response = self._get()

        tile = self._tile(response, "teams")
        # The name is printed beside the logo, so the image adds nothing to it.
        assert re.search(r'<img src="[^"]*wolves\.png" alt=""', tile)
        assert re.search(r'aria-hidden="true">BB</span>', tile)
        assert ">WW</span>" not in tile


class StandingsPartialTest(TestCase):
    def _render(
        self, language="en", season_slug="2025", rows=None, league_slug="test-league"
    ):
        row = {
            "rank": 1,
            "team__description": "Wolves",
            "games_played": 3,
            "wins": 2,
            "losses": 1,
            "diff": 0,
            "win_quotient": 0.6666,
        }
        dashboard = {
            "standings": [Group(name="Gruppe 1", rows=rows or [row])],
            "teams": [TeamChip(1, "Wolves", "W", None)],
            "league_slug": league_slug,
            "season_slug": season_slug,
        }
        with translation.override(language):
            return render_to_string(
                "gamedays/dashboard/standings.html", {"dashboard": dashboard}
            )

    def test_even_difference_has_no_sign_and_quotient_three_places(self):
        with self.assertNumQueries(0):
            html = self._render()

        cells = [
            " ".join(strip_tags(cell).split())
            for cell in re.findall(r"<td[^>]*>(.*?)</td>", html, re.DOTALL)
        ]
        assert cells == ["1", "Wolves", "3", "2", "1", "0", "0.667"]

    def test_phones_drop_games_played_and_quotient(self):
        with self.assertNumQueries(0):
            html = self._render()

        hidden = [
            " ".join(strip_tags(header).split())
            for header in re.findall(
                r'<th scope="col" class="d-none d-md-table-cell">(.*?)</th>',
                html,
                re.DOTALL,
            )
        ]
        assert hidden == ["Pld", "Pct"]
        assert html.count("d-none d-md-table-cell") == 4

    def test_no_full_table_link_without_a_season_slug(self):
        with self.assertNumQueries(0):
            html = self._render(season_slug="")

        assert "<a " not in html

    def test_no_full_table_link_without_a_league_slug(self):
        with self.assertNumQueries(0):
            html = self._render(league_slug="")

        assert "<a " not in html

    def test_tiles_are_translated(self):
        with self.assertNumQueries(0):
            german = self._render("de")
            english = self._render("en")

        assert "Tabelle" in german and "Ganze Tabelle" in german
        assert "Standings" in english and "Full table" in english
        assert "gamedays.dashboard" not in german + english
