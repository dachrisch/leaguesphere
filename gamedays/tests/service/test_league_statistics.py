import datetime

from django.db import connection, transaction
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from core.authz import Actor
from gameevents.service.vocabulary import (
    INTERCEPTION,
    PAT1,
    PAT2,
    SAFETY_1,
    SAFETY_2,
    TOUCHDOWN,
)
from gamedays.models import Gameday, Gameinfo, Season, TeamNameHistory
from gamedays.service.league_statistics import (
    PlayerStat,
    TeamStat,
    compute_league_statistics,
    top_players,
    top_teams,
)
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


class LeagueStatisticsTest(TestCase):
    def setUp(self):
        self.season = SeasonFactory(name=str(YEAR))
        self.league = LeagueFactory(name=LEAGUE)
        self.home = TeamFactory(name="H", description="Home Team")
        self.away = TeamFactory(name="A", description="Away Team")

    def _gameday(self, month=5, **kwargs):
        return GamedayFactory(
            date=datetime.date(YEAR, month, 1),
            season=self.season,
            league=self.league,
            **kwargs,
        )

    def _game(
        self,
        gameday,
        home=None,
        away=None,
        score=(14, 7),
        status=Gameinfo.STATUS_COMPLETED,
    ):
        gameinfo = GameinfoFactory(
            gameday=gameday, status=status, stage="Hauptrunde", standing="Gruppe 1"
        )
        GameresultFactory(
            gameinfo=gameinfo,
            team=home or self.home,
            fh=score[0],
            sh=0,
            pa=score[1],
            isHome=True,
        )
        GameresultFactory(
            gameinfo=gameinfo,
            team=away or self.away,
            fh=None,
            sh=score[1],
            pa=score[0],
        )
        return gameinfo

    def _log(self, gameinfo, event, player=7, team=None, value=None, **kwargs):
        if value is None:
            value = 6 if event == TOUCHDOWN else 1
        return TeamLogFactory(
            gameinfo=gameinfo,
            team=team or self.home,
            player=player,
            event=event,
            value=value,
            sequence=1,
            half=1,
            **kwargs,
        )

    def _compute(self):
        return compute_league_statistics(LEAGUE, YEAR, Actor())

    def _roster(self, gameday, team, jersey, first_name, last_name):
        player = Player.objects.create(
            person=PersonFactory(first_name=first_name, last_name=last_name),
            pass_number="1",
        )
        entry = Playerlist.objects.create(team=team, player=player)
        PlayerlistGameday.objects.create(
            playerlist=entry, gameday=gameday, gameday_jersey=jersey
        )
        return entry

    def test_player_points_and_counts_exclude_deleted_and_missed_logs(self):
        gameinfo = self._game(self._gameday())
        for event in (TOUCHDOWN, TOUCHDOWN, PAT1, INTERCEPTION, SAFETY_1, SAFETY_2):
            self._log(gameinfo, event)
        self._log(gameinfo, PAT2, value=2)
        self._log(gameinfo, PAT1, value=0)
        self._log(gameinfo, PAT2, value=0)
        self._log(gameinfo, TOUCHDOWN, isDeleted=True)
        self._log(gameinfo, TOUCHDOWN, player=None)
        TeamLogFactory(
            gameinfo=gameinfo,
            team=None,
            player=7,
            event=TOUCHDOWN,
            sequence=1,
            half=1,
        )
        self._log(gameinfo, "Spielzeit")

        with self.assertNumQueries(7):
            statistics = self._compute()

        assert statistics.players == [
            PlayerStat(
                label="#7",
                team_id=self.home.pk,
                team="Home Team",
                points=18,
                touchdowns=2,
                one_xp=1,
                two_xp=1,
                interceptions=1,
                safeties=2,
            )
        ]
        home = statistics.teams[0]
        assert (home.touchdowns, home.one_xp, home.two_xp) == (2, 1, 1)
        assert (home.interceptions, home.safeties) == (1, 2)

    def test_final_and_relegation_gamedays_are_not_counted(self):
        for name in ("Finale", "Relegation"):
            gameinfo = self._game(self._gameday(name=name))
            self._log(gameinfo, TOUCHDOWN)

        with self.assertNumQueries(4):
            statistics = self._compute()

        assert statistics.players == []
        assert statistics.teams == []

    def test_draft_gameday_is_hidden_from_anonymous(self):
        self._game(self._gameday())
        draft = self._game(self._gameday(month=6, status=Gameday.STATUS_DRAFT))
        self._log(draft, TOUCHDOWN)

        with self.assertNumQueries(7):
            statistics = self._compute()

        assert statistics.players == []
        assert [team.games for team in statistics.teams] == [1, 1]

    def test_the_callers_actor_decides_about_drafts(self):
        draft = self._game(self._gameday(status=Gameday.STATUS_DRAFT))
        self._log(draft, TOUCHDOWN)
        staff = Actor(user=UserFactory(is_staff=True))

        with self.assertNumQueries(8):
            statistics = compute_league_statistics(LEAGUE, YEAR, staff)

        assert [player.points for player in statistics.players] == [6]
        assert [team.games for team in statistics.teams] == [1, 1]

    def test_two_players_of_the_same_name_stay_two_rows(self):
        gameday = self._gameday()
        gameinfo = self._game(gameday)
        self._log(gameinfo, TOUCHDOWN)
        self._log(gameinfo, TOUCHDOWN, player=8)
        self._roster(gameday, self.home, 7, "Jane", "Doe")
        self._roster(gameday, self.home, 8, "Jane", "Doe")
        LeagueSeasonConfigFactory(
            league=self.league,
            season=self.season,
            show_player_names_in_season_statistics=True,
        )

        with self.assertNumQueries(8):
            statistics = self._compute()

        assert [(p.label, p.points) for p in statistics.players] == [
            ("Jane Doe", 6),
            ("Jane Doe", 6),
        ]

    def test_one_player_under_two_jerseys_is_one_row(self):
        first = self._gameday()
        second = self._gameday(month=6)
        entry = self._roster(first, self.home, 7, "Jane", "Doe")
        PlayerlistGameday.objects.create(
            playerlist=entry, gameday=second, gameday_jersey=9
        )
        self._log(self._game(first), TOUCHDOWN)
        self._log(self._game(second), TOUCHDOWN, player=9)
        LeagueSeasonConfigFactory(
            league=self.league,
            season=self.season,
            show_player_names_in_season_statistics=True,
        )

        with self.assertNumQueries(8):
            statistics = self._compute()

        assert [(p.label, p.points) for p in statistics.players] == [("Jane Doe", 12)]

    def test_two_seasons_of_the_same_name_do_not_break_the_settings(self):
        self._log(self._game(self._gameday()), TOUCHDOWN)
        # Season names are not unique.
        other = Season.objects.create(name=str(YEAR), slug="other")
        for season in (self.season, other):
            LeagueSeasonConfigFactory(
                league=self.league,
                season=season,
                ruleset=None,
                top_n_players_in_season_statistics=5 if season != other else 3,
            )

        with self.assertNumQueries(7):
            statistics = self._compute()

        assert statistics.top_n == 5

    def test_team_points_and_allowed_come_from_finished_results(self):
        gameday = self._gameday()
        finished = self._game(gameday, score=(14, 7))
        self._log(finished, INTERCEPTION)
        self._game(gameday, score=(6, 20))
        running = self._game(gameday, score=(50, 50), status="2. Halbzeit")
        self._log(running, TOUCHDOWN)
        for _ in range(3):
            self._log(running, INTERCEPTION)

        with self.assertNumQueries(7):
            statistics = self._compute()

        assert [
            (team.team, team.games, team.points, team.allowed)
            for team in statistics.teams
        ] == [("Away Team", 2, 27, 20), ("Home Team", 2, 20, 27)]
        home = statistics.teams[1]
        assert (home.interceptions, home.touchdowns) == (1, 0)
        assert home.interceptions_per_game == 0.5
        [player] = statistics.players
        assert (player.interceptions, player.touchdowns) == (4, 1)

    def test_team_names_are_the_historical_names_of_the_season(self):
        self._game(self._gameday())
        TeamNameHistory.objects.create(
            team=self.home,
            description="Old Home",
            name="OH",
            valid_until=datetime.date(YEAR, 12, 1),
        )

        with self.assertNumQueries(7):
            statistics = self._compute()

        assert [team.team for team in statistics.teams] == ["Old Home", "Away Team"]

    def test_jersey_labels_when_names_disabled(self):
        gameday = self._gameday()
        self._log(self._game(gameday), TOUCHDOWN)
        self._roster(gameday, self.home, 7, "Jane", "Doe")
        LeagueSeasonConfigFactory(
            league=self.league,
            season=self.season,
            top_n_players_in_season_statistics=5,
        )

        with self.assertNumQueries(7):
            statistics = self._compute()

        assert [player.label for player in statistics.players] == ["#7"]
        assert statistics.show_names is False
        assert statistics.top_n == 5

    def test_names_when_enabled_with_fallback_to_jersey(self):
        gameday = self._gameday()
        gameinfo = self._game(gameday)
        self._log(gameinfo, TOUCHDOWN)
        self._log(gameinfo, TOUCHDOWN, player=8)
        self._log(gameinfo, TOUCHDOWN, player=7, team=self.away)
        self._roster(gameday, self.home, 7, "Jane", "Doe")
        LeagueSeasonConfigFactory(
            league=self.league,
            season=self.season,
            show_player_names_in_season_statistics=True,
        )

        with self.assertNumQueries(8):
            statistics = self._compute()

        assert [(player.team, player.label) for player in statistics.players] == [
            ("Away Team", "#7"),
            ("Home Team", "#8"),
            ("Home Team", "Jane Doe"),
        ]
        assert statistics.show_names is True

    def _two_seasons_with_one_player(self, first_shows, second_shows):
        first = self._gameday()
        second = GamedayFactory(
            date=datetime.date(YEAR, 6, 1),
            season=SeasonFactory(name="second"),
            league=self.league,
        )
        player = Player.objects.create(
            person=PersonFactory(first_name="Jane", last_name="Doe"),
            pass_number="1",
        )
        entry = Playerlist.objects.create(team=self.home, player=player)
        for gameday, shows in ((first, first_shows), (second, second_shows)):
            self._log(self._game(gameday), TOUCHDOWN)
            PlayerlistGameday.objects.create(
                playerlist=entry, gameday=gameday, gameday_jersey=7
            )
            LeagueSeasonConfigFactory(
                league=self.league,
                season=gameday.season,
                ruleset=None,
                show_player_names_in_season_statistics=shows,
            )

    def test_one_player_is_one_row_across_two_seasons_of_a_year(self):
        self._two_seasons_with_one_player(True, True)

        with self.assertNumQueries(8):
            statistics = self._compute()

        assert [(p.label, p.points) for p in statistics.players] == [("Jane Doe", 12)]

    def test_each_seasons_name_setting_is_honoured(self):
        for first_shows, second_shows in ((True, False), (False, True)):
            with self.subTest(first=first_shows, second=second_shows):
                savepoint = transaction.savepoint_create()
                self._two_seasons_with_one_player(first_shows, second_shows)

                with self.assertNumQueries(8):
                    statistics = self._compute()

                assert sorted((p.label, p.points) for p in statistics.players) == [
                    ("#7", 6),
                    ("Jane Doe", 6),
                ]
                assert statistics.show_names is True
                transaction.savepoint_rollback(savepoint)

    def test_no_logs_gives_empty_players_but_teams(self):
        self._game(self._gameday())

        with self.assertNumQueries(7):
            statistics = self._compute()

        assert statistics.players == []
        assert [team.team for team in statistics.teams] == ["Home Team", "Away Team"]
        assert statistics.top_n == 10

    def test_unknown_league_is_empty(self):
        with self.assertNumQueries(2):
            statistics = compute_league_statistics("nope", 1999, Actor())

        assert (statistics.players, statistics.teams) == ([], [])
        assert (statistics.top_n, statistics.show_names) == (10, False)

    def test_a_season_of_the_year_without_the_league_has_no_config(self):
        with self.assertNumQueries(5):
            statistics = compute_league_statistics("nope", YEAR, Actor())

        assert (statistics.players, statistics.top_n) == ([], 10)

    def test_query_count_constant(self):
        gameday = self._gameday()
        self._log(self._game(gameday), TOUCHDOWN)
        with CaptureQueriesContext(connection) as one:
            self._compute()
        for month in (6, 7):
            home = TeamFactory(name=f"H{month}")
            gameinfo = self._game(
                self._gameday(month=month),
                home=home,
                away=TeamFactory(name=f"A{month}"),
            )
            self._log(gameinfo, TOUCHDOWN, team=home)

        with self.assertNumQueries(len(one)):
            statistics = self._compute()

        assert len(statistics.players) == 3


def _player(label, **values):
    fields = dict.fromkeys(
        (
            "points",
            "touchdowns",
            "one_xp",
            "two_xp",
            "interceptions",
            "safeties",
        ),
        0,
    )
    fields.update(values)
    return PlayerStat(label=label, team_id=1, team="T", **fields)


def _team(name, games, **values):
    fields = dict.fromkeys(
        (
            "points",
            "allowed",
            "touchdowns",
            "one_xp",
            "two_xp",
            "interceptions",
            "safeties",
        ),
        0,
    )
    fields.update(values)
    return TeamStat(team_id=1, team=name, games=games, **fields)


class RankingTest(TestCase):
    def test_players_use_competition_rank_and_keep_ties(self):
        players = [
            _player("d", points=6),
            _player("c", points=12),
            _player("b", points=12),
            _player("a", points=18),
            _player("zero"),
        ]

        with self.assertNumQueries(0):
            ranked = top_players(players, "points", 2)
            everyone = top_players(players, "points", 10)

        assert [(rank, player.label) for rank, player in ranked] == [
            (1, "a"),
            (2, "b"),
            (2, "c"),
        ]
        assert [rank for rank, _ in everyone] == [1, 2, 2, 4]

    def test_per_game_ranking_beats_total(self):
        teams = [
            _team("Busy", 4, points=40, allowed=40, interceptions=4),
            _team("Sharp", 2, points=30, allowed=10, interceptions=4),
            _team("Idle", 0, points=99, interceptions=99),
        ]

        with self.assertNumQueries(0):
            assert [t.team for t in top_teams(teams, "points_per_game", 3)] == [
                "Sharp",
                "Busy",
            ]
            assert [t.team for t in top_teams(teams, "interceptions_per_game", 1)] == [
                "Sharp"
            ]

    def test_fewest_allowed_ascending(self):
        teams = [
            _team("B", 1, allowed=20),
            _team("C", 1, allowed=5),
            _team("A", 1, allowed=20),
        ]

        with self.assertNumQueries(0):
            ranked = top_teams(teams, "allowed_per_game", 3, ascending=True)

        assert [t.team for t in ranked] == ["C", "A", "B"]

    def test_per_game_values_without_games_are_zero(self):
        team = _team("A", 0, points=10, allowed=10, interceptions=10)

        with self.assertNumQueries(0):
            assert (
                team.points_per_game,
                team.allowed_per_game,
                team.interceptions_per_game,
            ) == (0, 0, 0)
