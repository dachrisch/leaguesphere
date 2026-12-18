"""F7 (#3203): the GDPR switch for player names in the public ticker.

The switch is one boolean per league season, defaults to off, and only a true
value may put a player's last name into a public liveticker payload. A name is
resolved from the gameday roster snapshot by (team, gameday jersey), never
guessed: an unlisted or ambiguous jersey is served as the number alone.
"""

from datetime import time

from django.test import TestCase

from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    LeagueFactory,
    SeasonFactory,
    TeamLogFactory,
)
from league_table.tests.setup_factories.factories_leaguetable import (
    LeagueSeasonConfigFactory,
)
from liveticker.service.liveticker_service import LivetickerService
from liveticker.service.version import liveticker_version
from liveticker.tests.event_feed_support import make_live_game
from roster.tests.setup_factories.factories_roster import (
    PlayerlistFactory,
    PlayerlistGamedayFactory,
)


class PlayerNameFlagTest(TestCase):
    def setUp(self):
        self.gameday = GamedayFactory()
        self.game, self.home, self.away = make_live_game(
            "f7", gameday=self.gameday, scheduled=time(10, 0)
        )
        self.roster_entry = PlayerlistFactory(
            team=self.home,
            jersey_number=7,
            player__person__first_name="Anna",
            player__person__last_name="Müller",
        )
        PlayerlistGamedayFactory(
            playerlist=self.roster_entry,
            gameday=self.gameday,
            gameday_jersey=7,
        )
        self.tick = TeamLogFactory(
            gameinfo=self.game,
            team=self.home,
            author=self.gameday.author,
            event="Touchdown",
            player=7,
            created_time=time(10, 0),
            half=1,
            sequence=1,
        )

    def config(self, **kwargs):
        return LeagueSeasonConfigFactory(
            league=kwargs.pop("league", self.gameday.league),
            season=kwargs.pop("season", self.gameday.season),
            **kwargs,
        )

    def payload(self):
        return LivetickerService([], [], [self.gameday.pk]).get_liveticker_as_json()

    def tick_texts(self):
        return [tick["text"] for tick in self.payload()[0]["ticks"]]

    def add_tick(self, **kwargs):
        return TeamLogFactory(
            gameinfo=self.game,
            team=kwargs.pop("team", self.home),
            author=self.gameday.author,
            created_time=time(10, 0),
            half=1,
            **kwargs,
        )

    # query-assertion-exempt: behavior assertion; F7's query budgets are pinned in the test_*_query_* tests
    def test_the_flag_defaults_to_off_and_the_name_stays_out(self):
        config = self.config()

        assert config.show_player_names_in_liveticker is False
        assert self.tick_texts() == ["Touchdown: #7"]
        assert "Müller" not in str(self.payload())

    # query-assertion-exempt: behavior assertion; F7's query budgets are pinned in the test_*_query_* tests
    def test_the_flag_on_shows_the_jersey_and_the_last_name(self):
        self.config(show_player_names_in_liveticker=True)

        assert self.tick_texts() == ["Touchdown: #7 Müller"]

    # query-assertion-exempt: behavior assertion; F7's query budgets are pinned in the test_*_query_* tests
    def test_another_league_seasons_flag_does_not_leak(self):
        other = GamedayFactory(
            league=LeagueFactory(name="other-league"),
            season=SeasonFactory(name="2024"),
        )
        self.config(
            league=other.league,
            season=other.season,
            show_player_names_in_liveticker=True,
        )

        assert self.tick_texts() == ["Touchdown: #7"]

    # query-assertion-exempt: behavior assertion; F7's query budgets are pinned in the test_*_query_* tests
    def test_a_flag_flip_changes_the_feed_version(self):
        config = self.config()
        before, _ = liveticker_version("q", [], [self.gameday.pk])

        config.show_player_names_in_liveticker = True
        config.save()
        after, _ = liveticker_version("q", [], [self.gameday.pk])

        assert before != after

    # query-assertion-exempt: behavior assertion; F7's query budgets are pinned in the test_*_query_* tests
    def test_an_unlisted_jersey_keeps_the_number_only(self):
        self.config(show_player_names_in_liveticker=True)
        self.add_tick(event="Safety", player=9, sequence=2)

        assert "Safety: #9" in self.tick_texts()

    # query-assertion-exempt: behavior assertion; F7's query budgets are pinned in the test_*_query_* tests
    def test_an_ambiguous_jersey_is_served_without_a_name(self):
        self.config(show_player_names_in_liveticker=True)
        second = PlayerlistFactory(
            team=self.home,
            jersey_number=8,
            player__person__last_name="Schmidt",
        )
        PlayerlistGamedayFactory(
            playerlist=second,
            gameday=self.gameday,
            gameday_jersey=7,
        )

        assert self.tick_texts() == ["Touchdown: #7"]

    # query-assertion-exempt: behavior assertion; F7's query budgets are pinned in the test_*_query_* tests
    def test_a_tick_without_a_jersey_never_gets_a_name(self):
        self.config(show_player_names_in_liveticker=True)
        self.add_tick(event="Auszeit", player=None, input="00:01", sequence=2)

        texts = self.tick_texts()

        assert "Auszeit - 00:01" in texts
        assert all("Müller" not in text for text in texts if "Auszeit" in text)

    # query-assertion-exempt: behavior assertion; F7's query budgets are pinned in the test_*_query_* tests
    def test_a_name_is_not_attributed_to_the_other_team(self):
        self.config(show_player_names_in_liveticker=True)
        self.add_tick(event="Touchdown", player=7, team=self.away, sequence=2)

        texts = self.tick_texts()

        assert texts.count("Touchdown: #7 Müller") == 1
        assert texts.count("Touchdown: #7") == 1

    def test_a_game_without_a_league_season_is_skipped(self):
        self.config(show_player_names_in_liveticker=True)
        game = {
            "id": self.game.pk,
            "gameday": self.gameday.pk,
            "scheduled_date": self.gameday.date,
            "teamlog": [{"team_id": self.home.pk, "player": 7}],
        }

        # The service constructor resolves the gameday ids (1); no name query.
        with self.assertNumQueries(1):
            LivetickerService([], [], [self.gameday.pk])._apply_player_names([game])

        assert "player_name" not in game["teamlog"][0]

    def test_a_tick_without_a_team_is_skipped(self):
        self.config(show_player_names_in_liveticker=True)
        game = {
            "id": self.game.pk,
            "gameday__league_id": self.gameday.league_id,
            "gameday__season_id": self.gameday.season_id,
            "gameday": self.gameday.pk,
            "scheduled_date": self.gameday.date,
            "teamlog": [{"team_id": None, "player": 7}],
        }

        # Constructor 1 + the config lookup 1; no roster query without a team.
        with self.assertNumQueries(2):
            LivetickerService([], [], [self.gameday.pk])._apply_player_names([game])

        assert "player_name" not in game["teamlog"][0]

    def test_the_config_query_is_one_for_the_whole_response(self):
        self.config()
        self.add_tick(event="Safety", player=9, sequence=2)

        with self.assertNumQueries(7):
            LivetickerService([], [], [self.gameday.pk]).get_liveticker_as_json()

    def test_the_roster_query_does_not_grow_with_games(self):
        self.config(show_player_names_in_liveticker=True)
        make_live_game("f7-second", gameday=self.gameday, scheduled=time(11, 0))

        with self.assertNumQueries(8):
            LivetickerService([], [], [self.gameday.pk]).get_liveticker_as_json()

    def test_the_version_query_count_with_ticks_is_pinned(self):
        self.config(show_player_names_in_liveticker=True)

        with self.assertNumQueries(8):
            liveticker_version("q", [], [self.gameday.pk])
