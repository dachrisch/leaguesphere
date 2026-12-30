import datetime
from unittest.mock import patch

from django.core.cache import caches
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from core.authz import Actor
from gamedays.models import Gameday, Gameinfo, League, Season, TeamNameHistory
from gamedays.service.league_dashboard import Group, TeamChip, build_dashboard
from gamedays.tests.setup_factories.factories import (
    ClubFactory,
    GamedayFactory,
    GameinfoFactory,
    GameresultFactory,
    LeagueFactory,
    SeasonFactory,
    SeasonLeagueTeamFactory,
    TeamFactory,
    UserFactory,
)
from league_table.tests.setup_factories.factories_leaguetable import (
    LeagueRulesetFactory,
    LeagueSeasonConfigFactory,
    TieBreakStepFactory,
)
from league_table.models import LeagueRulesetTieBreak

LEAGUE = "Test_League (A)"
TODAY = datetime.date(2025, 6, 15)
YEAR = TODAY.year


@override_settings(LIVETICKER_V2_ENABLED=True, TIME_ZONE="Europe/Berlin")
class LeagueDashboardTest(TestCase):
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

    def _gameday(self, month=6, day=15, **kwargs):
        kwargs.setdefault("season", self.season)
        return GamedayFactory(
            date=datetime.date(YEAR, month, day), league=self.league, **kwargs
        )

    def _game(
        self,
        gameday,
        home=None,
        away=None,
        status=Gameinfo.STATUS_COMPLETED,
        standing="Gruppe 1",
        score=(14, 7),
        scheduled="10:00",
    ):
        gameinfo = GameinfoFactory(
            gameday=gameday,
            status=status,
            stage="Hauptrunde",
            standing=standing,
            scheduled=scheduled,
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
            fh=score[1],
            sh=0,
            pa=score[0],
        )
        return gameinfo

    def _roster(self, *teams):
        SeasonLeagueTeamFactory(season=self.season, league=self.league, teams=teams)

    def _config(self, **kwargs):
        config = LeagueSeasonConfigFactory(
            league=self.league, season=self.season, **kwargs
        )
        config.leagues_for_league_points.add(self.league)
        if config.ruleset is not None:
            self._tie_break(config.ruleset)
        return config

    def _tie_break(self, ruleset):
        for order, key in enumerate(("win_quotient", "name_ascending"), start=1):
            LeagueRulesetTieBreak.objects.get_or_create(
                ruleset=ruleset,
                step=TieBreakStepFactory(key=key),
                defaults={
                    "order": order,
                    "sort_order": "ascending" if order == 2 else "descending",
                },
            )

    def _build(self, league=LEAGUE, year=YEAR):
        return build_dashboard(league, year, Actor())

    def test_empty_league(self):
        with self.assertNumQueries(5):
            dashboard = self._build("nope", 1999)

        assert (dashboard.first_date, dashboard.last_date) == (None, None)
        assert (
            dashboard.team_count,
            dashboard.gameday_count,
            dashboard.gamedays_played,
            dashboard.gamedays_counted,
            dashboard.games_finished,
            dashboard.games_total,
        ) == (0, 0, 0, 0, 0, 0)
        assert dashboard.years == []
        assert dashboard.today == dashboard.upcoming == dashboard.past == []
        assert dashboard.teams == dashboard.standings == []
        assert dashboard.league_id is None
        assert (dashboard.league_slug, dashboard.season_slug) == ("", "")

    def test_the_calendar_feed_stays_for_an_empty_non_current_year(self):
        self._gameday(month=5, day=1)

        with self.assertNumQueries(7):
            current = self._build()
        with self.assertNumQueries(5):
            empty = self._build(year=YEAR - 3)

        # The feed is league-wide: the year does not change it.
        assert empty.calendar_url == current.calendar_url != ""
        assert empty.webcal_url == current.webcal_url

    def test_header_and_slugs(self):
        self._gameday(month=3, day=1)
        self._gameday(month=9, day=1)
        GamedayFactory(
            date=datetime.date(YEAR - 1, 5, 1),
            season=SeasonFactory(name="old"),
            league=self.league,
        )

        with self.assertNumQueries(7):
            dashboard = self._build()

        assert (dashboard.league_name, dashboard.year) == (LEAGUE, YEAR)
        assert dashboard.years == [YEAR, YEAR - 1]
        assert dashboard.first_date == datetime.date(YEAR, 3, 1)
        assert dashboard.last_date == datetime.date(YEAR, 9, 1)
        assert dashboard.gameday_count == 2
        assert dashboard.league_id == self.league.pk
        assert dashboard.league_slug == self.league.slug
        assert dashboard.season_slug == self.season.slug

    def test_gamedays_are_split_into_today_upcoming_and_past(self):
        self._gameday(month=4, day=1, name="April")
        self._gameday(month=5, day=1, name="May B")
        self._gameday(month=5, day=1, name="May A")
        today = self._gameday(name="Today", address="Field 1")
        self._gameday(month=8, day=1, name="August")
        self._gameday(month=7, day=1, name="July")
        self._game(today, status=Gameinfo.STATUS_PUBLISHED, scheduled="18:00")

        with self.assertNumQueries(10):
            dashboard = self._build()

        assert [row.name for row in dashboard.today] == ["Today"]
        assert [row.name for row in dashboard.upcoming] == ["July", "August"]
        assert [row.name for row in dashboard.past] == ["May A", "May B", "April"]
        [row] = dashboard.today
        assert (row.id, row.date, row.address, row.game_count) == (
            today.pk,
            TODAY,
            "Field 1",
            1,
        )
        assert row.status["live"] is False
        assert row.running == []
        assert dashboard.past[0].status is None
        assert dashboard.past[0].game_count == 0

    def test_played_and_finished_leave_out_finals_and_relegation(self):
        played = self._gameday(month=5, day=1)
        self._game(played)
        self._game(played, status=Gameinfo.STATUS_PUBLISHED)
        self._gameday(name="Today")
        self._gameday(month=7, day=1)
        for name in ("Finale", "relegation"):
            self._game(self._gameday(month=4, day=1, name=name))

        with self.assertNumQueries(10):
            dashboard = self._build()

        assert (dashboard.gamedays_played, dashboard.gamedays_counted) == (1, 3)
        assert (dashboard.games_finished, dashboard.games_total) == (1, 2)
        assert dashboard.gameday_count == 5

    def test_todays_gameday_counts_as_played_once_all_its_games_are_finished(self):
        today = self._gameday(name="Today")
        self._game(today)
        last = self._game(today, status=Gameinfo.STATUS_PUBLISHED)

        with self.assertNumQueries(10):
            assert self._build().gamedays_played == 0

        Gameinfo.objects.filter(pk=last.pk).update(status=Gameinfo.STATUS_COMPLETED)
        caches["snapshot"].clear()
        with self.assertNumQueries(10):
            dashboard = self._build()

        assert (dashboard.gamedays_played, dashboard.gamedays_counted) == (1, 1)
        assert (dashboard.games_finished, dashboard.games_total) == (2, 2)

    def test_draft_gameday_is_hidden_from_anonymous(self):
        self._game(self._gameday(month=5, day=1))
        hidden = TeamFactory(name="X", description="Hidden Team")
        self._game(
            self._gameday(month=9, day=1, status=Gameday.STATUS_DRAFT), home=hidden
        )
        self._game(self._gameday(status=Gameday.STATUS_DRAFT), home=hidden)

        with self.assertNumQueries(9):
            dashboard = self._build()

        assert dashboard.gameday_count == 1
        assert dashboard.last_date == datetime.date(YEAR, 5, 1)
        assert dashboard.today == dashboard.upcoming == []
        assert (dashboard.gamedays_counted, dashboard.games_total) == (1, 1)
        assert [team.name for team in dashboard.teams] == [
            "Away Bears",
            "Home Wolves",
        ]

    def test_teams_come_from_the_season_assignment(self):
        self.home.logo = "teammanager/logos/wolves.png"
        self.home.save()
        owls = TeamFactory(name="O", description="(Night) owls club")
        self._roster(self.home, owls)
        self._game(self._gameday(month=5, day=1))

        with self.assertNumQueries(8):
            dashboard = self._build()

        assert dashboard.teams == [
            TeamChip(
                team_id=owls.pk, name="(Night) owls club", initials="NO", logo_url=None
            ),
            TeamChip(
                team_id=self.home.pk,
                name="Home Wolves",
                initials="HW",
                logo_url=self.home.logo.url,
            ),
        ]
        assert dashboard.team_count == 2

    def _club_with_logo(self):
        return ClubFactory(logo="teammanager/logos/club.png")

    def test_a_team_without_a_logo_shows_its_club_logo(self):
        club = self._club_with_logo()
        self.home.club = self.away.club = club
        self.home.save()
        self.away.save()
        self._roster(self.home, self.away)
        self._game(self._gameday(month=5, day=1))

        with self.assertNumQueries(8):
            dashboard = self._build()

        assert [team.logo_url for team in dashboard.teams] == [club.logo.url] * 2

    def test_fallback_teams_show_their_club_logo_without_extra_queries(self):
        self.home.club = self.away.club = self._club_with_logo()
        self.home.save()
        self.away.save()
        self._game(self._gameday(month=5, day=1))

        with self.assertNumQueries(9):
            dashboard = self._build()

        assert [team.logo_url for team in dashboard.teams] == [
            self.home.club.logo.url
        ] * 2

    def test_an_sg_never_shows_a_club_logo(self):
        sg = TeamFactory(name="SG", description="SG Owls", is_sg=True)
        sg.sg_clubs.add(self._club_with_logo(), self._club_with_logo())
        self._roster(sg)

        with self.assertNumQueries(10):
            dashboard = self._build()

        assert [team.logo_url for team in dashboard.teams] == [None]

    def test_teams_fall_back_to_the_results_with_historical_names(self):
        solo = TeamFactory(name="S", description="Solo")
        gameday = self._gameday(month=5, day=1)
        self._game(gameday, away=solo)
        self._game(gameday, away=solo)
        TeamNameHistory.objects.create(
            team=self.home,
            description="Old Foxes",
            name="OF",
            valid_until=datetime.date(YEAR, 12, 1),
        )

        with self.assertNumQueries(9):
            dashboard = self._build()

        assert [(team.name, team.initials) for team in dashboard.teams] == [
            ("Old Foxes", "OF"),
            ("Solo", "S"),
        ]
        assert dashboard.team_count == 2

    def test_standings_are_grouped(self):
        third = TeamFactory(name="C", description="Cats")
        fourth = TeamFactory(name="D", description="Dogs")
        self._roster(self.home, self.away, third, fourth)
        self._config()
        gameday = self._gameday(month=5, day=1)
        self._game(gameday)
        self._game(gameday, home=third, away=fourth, standing="Gruppe 2")

        with self.assertNumQueries(20):
            groups = self._build().standings

        assert [group.name for group in groups] == ["Gruppe 1", "Gruppe 2"]
        assert all(isinstance(group, Group) for group in groups)
        assert [(row["rank"], row["team__description"]) for row in groups[1].rows] == [
            (1, "Cats"),
            (2, "Dogs"),
        ]
        assert groups[0].rows[0]["wins"] == 1

    def test_teams_without_a_finished_game_are_not_ranked(self):
        cats = TeamFactory(name="C", description="Cats")
        dogs = TeamFactory(name="D", description="Dogs")
        self._roster(self.home, self.away, cats, dogs)
        self._config()
        self._game(self._gameday(month=5, day=1))

        with self.assertNumQueries(20):
            dashboard = self._build()

        assert [group.name for group in dashboard.standings] == ["Gruppe 1"]
        assert [row["team__description"] for row in dashboard.standings[0].rows] == [
            "Home Wolves",
            "Away Bears",
        ]
        assert dashboard.team_count == 4

    def test_no_standings_before_the_first_finished_game(self):
        self._roster(self.home, self.away)
        self._config()
        self._game(self._gameday(month=7, day=1), status=Gameinfo.STATUS_PUBLISHED)

        with self.assertNumQueries(20):
            dashboard = self._build()

        assert dashboard.standings == []
        assert dashboard.team_count == 2

    def test_placeholder_teams_are_left_out_of_the_fallback_teams(self):
        winner = TeamFactory(name="W", description="Gewinner HF1", location="dummy")
        self._game(self._gameday(month=5, day=1), home=winner)

        with self.assertNumQueries(9):
            dashboard = self._build()

        assert [team.name for team in dashboard.teams] == ["Away Bears"]
        assert dashboard.team_count == 1

    def test_no_standings_without_config(self):
        self._roster(self.home, self.away)
        self._game(self._gameday(month=5, day=1))

        with self.assertNumQueries(8):
            dashboard = self._build()

        assert dashboard.standings == []

    def test_no_standings_without_ruleset_or_assigned_teams(self):
        self._game(self._gameday(month=5, day=1))
        config = self._config(ruleset=None)

        with self.assertNumQueries(9):
            assert self._build().standings == []

        config.ruleset = LeagueRulesetFactory()
        config.save()
        self._tie_break(config.ruleset)
        with self.assertNumQueries(17):
            assert self._build().standings == []

    def test_ruleset_without_tie_break_steps_leaves_standings_empty(self):
        self._roster(self.home, self.away)
        config = self._config()
        LeagueRulesetTieBreak.objects.filter(ruleset=config.ruleset).delete()
        self._game(self._gameday(month=5, day=1))

        with self.assertNoLogs("gamedays.service.league_dashboard", "ERROR"):
            with self.assertNumQueries(17):
                dashboard = self._build()

        assert dashboard.standings == []
        assert dashboard.gameday_count == 1

    def test_unexpected_ranking_errors_leave_the_page(self):
        self._roster(self.home, self.away)
        self._config()
        self._game(self._gameday(month=5, day=1))

        with (
            patch(
                "gamedays.service.league_dashboard.league_table_hooks.build_standings",
                side_effect=KeyError("boom"),
            ),
            self.assertLogs("gamedays.service.league_dashboard", "ERROR") as logs,
            self.assertNumQueries(8),
        ):
            dashboard = self._build()

        assert dashboard.standings == []
        assert "KeyError" in logs.output[0]

    def test_a_draft_gamedays_finished_game_does_not_rank(self):
        self._roster(self.home, self.away)
        self._config()
        self._game(self._gameday(month=5, day=1, status=Gameday.STATUS_DRAFT))

        with self.assertNumQueries(21):
            dashboard = self._build()

        assert dashboard.standings == []

    def test_a_published_gamedays_finished_game_ranks(self):
        self._roster(self.home, self.away)
        self._config()
        self._game(self._gameday(month=5, day=1))

        with self.assertNumQueries(20):
            dashboard = self._build()

        assert [group.name for group in dashboard.standings] == ["Gruppe 1"]

    def test_team_chips_use_the_same_league_as_the_standings(self):
        # League names are not unique: a same-named league must not add teams.
        other = League.objects.create(name=LEAGUE, slug="other-league")
        self._roster(self.home)
        SeasonLeagueTeamFactory(season=self.season, league=other, teams=[self.away])
        self._config()
        self._gameday(month=5, day=1)

        with self.assertNumQueries(20):
            dashboard = self._build()

        assert [chip.name for chip in dashboard.teams] == ["Home Wolves"]

    def test_live_games_are_attached_to_their_gameday(self):
        live = self._gameday(name="Live")
        running = self._game(live, status="1. Halbzeit", score=(6, 0))
        # The feed also returns the earliest unfinished slot, which is not running.
        self._game(live, status=Gameinfo.STATUS_PUBLISHED, scheduled="09:00")
        quiet = self._gameday(name="Quiet")
        self._game(quiet, status=Gameinfo.STATUS_PUBLISHED, scheduled="18:00")
        second_live = self._gameday(name="Second live")
        other = self._game(second_live, status="2. Halbzeit", score=(12, 0))

        # Two live gamedays: the feed costs queries per live gameday.
        with self.assertNumQueries(20):
            dashboard = self._build()

        first, idle, last = dashboard.today
        assert first.status["live"] is True
        assert [game["gameId"] for game in first.running] == [running.pk]
        assert first.running[0]["home"]["score"] == 6
        assert idle.running == []
        assert [game["gameId"] for game in last.running] == [other.pk]
        assert last.running[0]["home"]["score"] == 12

    def test_running_games_of_one_slot_are_ordered_by_field(self):
        live = self._gameday(name="Live")
        self._game(live, status="1. Halbzeit")
        feed = [
            {"gameday": {"id": live.pk}, "status": "1. Halbzeit", "field": field}
            for field in (2, 3, 1)
        ]

        # The feed orders by the slot only.
        with (
            patch("gamedays.service.liveticker_hooks.live_feed", return_value=feed),
            self.assertNumQueries(10),
        ):
            [row] = self._build().today

        assert [game["field"] for game in row.running] == [1, 2, 3]

    def test_staff_see_a_draft_of_today_without_status_and_scores(self):
        self._game(self._gameday(status=Gameday.STATUS_DRAFT), status="1. Halbzeit")
        staff = Actor(user=UserFactory(is_staff=True))

        with self.assertNumQueries(11):
            dashboard = build_dashboard(LEAGUE, YEAR, staff)

        [row] = dashboard.today
        assert (row.status, row.running) == (None, [])
        assert dashboard.gameday_count == 1

    def test_two_seasons_of_the_same_name_keep_the_standings(self):
        self._roster(self.home, self.away)
        self._config()
        self._game(self._gameday(month=5, day=1))
        # Season names are not unique.
        other = Season.objects.create(name=str(YEAR), slug="other")
        LeagueSeasonConfigFactory(league=self.league, season=other, ruleset=None)

        with self.assertNumQueries(20):
            dashboard = self._build()

        assert [group.name for group in dashboard.standings] == ["Gruppe 1"]

    def _add_pair(self, teams, month):
        pair = [TeamFactory(name=f"{side}{month}") for side in "HA"]
        teams.extend(pair)
        self._game(self._gameday(month=month, day=1), home=pair[0], away=pair[1])

    def test_query_count_constant(self):
        self._config()
        teams = [self.home, self.away]
        self._add_pair(teams, 1)
        assignment = SeasonLeagueTeamFactory(
            season=self.season, league=self.league, teams=teams
        )
        with CaptureQueriesContext(connection) as one:
            assert self._build().standings
        for month in (2, 7, 8):
            self._add_pair(teams, month)
        assignment.teams.add(*teams)

        with self.assertNumQueries(len(one)):
            dashboard = self._build()

        assert dashboard.gameday_count == 4
        assert dashboard.team_count == 10
        assert dashboard.standings

    def test_query_count_constant_with_fallback_teams(self):
        self._config()
        teams = []
        self._add_pair(teams, 1)
        with CaptureQueriesContext(connection) as one:
            assert self._build().team_count == 2
        for month in (2, 7, 8):
            self._add_pair(teams, month)

        with self.assertNumQueries(len(one)):
            dashboard = self._build()

        assert dashboard.team_count == 8
