"""Unit tests for the shared club metric helpers (gamedays shard, #3244)."""

from datetime import date, time

from django.test import TestCase

from gamedays.models import (
    Club,
    Gameinfo,
    Gameday,
    League,
    Season,
    SeasonLeagueTeam,
    Team,
    TeamCategory,
)
from gamedays.service.club_metrics import (
    ADULTS,
    UNKNOWN,
    WOMEN,
    YOUTH,
    category_bucket,
    club_team_queryset,
    resolve_club,
    safe_numeric_pk,
    season_aggregates,
    venue_gameday_q,
)
from gamedays.service.sg_service import set_sg_clubs
from gamedays.tests.setup_factories.factories import GamedayFactory
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches


class PureHelperTests(TestCase):
    def test_safe_numeric_pk_handles_non_decimal_too_long_and_valid_values(self):
        with self.assertNumQueries(0):
            assert safe_numeric_pk("abc") is None
            assert safe_numeric_pk("1" * 19) is None
            assert safe_numeric_pk("²") is None
            assert safe_numeric_pk("123") == 123
            assert safe_numeric_pk(" 45 ") == 45

    def test_category_bucket_groups_all_categories(self):
        with self.assertNumQueries(0):
            assert category_bucket(TeamCategory.WOMEN) == WOMEN
            assert category_bucket(TeamCategory.ADULTS) == ADULTS
            assert category_bucket(TeamCategory.YOUTH_U13) == YOUTH
            assert category_bucket("") == UNKNOWN

    def test_venue_gameday_q_handles_missing_name_street_and_both(self):
        with self.assertNumQueries(0):
            assert venue_gameday_q(Club(name="None")) is None
            name_only = venue_gameday_q(Club(name="Name", venue_name="Sportpark"))
            street_only = venue_gameday_q(
                Club(name="Street", venue_street="Stadionallee 5")
            )
            both = venue_gameday_q(
                Club(
                    name="Both",
                    venue_name="Sportpark",
                    venue_street="Stadionallee 5",
                )
            )
        assert "address__icontains" in str(name_only)
        assert "Sportpark" in str(name_only)
        assert "address__icontains" in str(street_only)
        assert "Stadionallee 5" in str(street_only)
        assert "Sportpark" in str(both) and "Stadionallee 5" in str(both)


class ResolverTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.club = Club.objects.create(name="Augsburg Centurions")

    def test_resolve_club_handles_missing_blank_slug_id_and_unknown(self):
        from gamedays.service.club_metrics import select_club

        with self.assertNumQueries(0):
            assert resolve_club(None) is None
            assert resolve_club("   ") is None
            assert select_club([self.club], "") is None
            assert select_club([self.club], "999999") is None
            assert select_club([self.club], self.club.slug) == self.club
            assert select_club([self.club], str(self.club.pk)) == self.club
        with self.assertNumQueries(1):
            assert resolve_club(self.club.slug).pk == self.club.pk
        with self.assertNumQueries(1):
            assert resolve_club(str(self.club.pk)).pk == self.club.pk
        with self.assertNumQueries(1):
            assert resolve_club("no-such-club") is None


class ClubTeamAndAggregateTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.club = Club.objects.create(name="Club One", venue_name="Park")
        cls.other_club = Club.objects.create(name="Club Two")
        cls.own = Team.objects.create(
            name="Own",
            description="Own Team",
            location="Augsburg",
            club=cls.club,
            category=TeamCategory.ADULTS,
        )
        cls.sg = Team.objects.create(
            name="SG",
            description="SG Team",
            location="Augsburg",
            is_sg=True,
            category=TeamCategory.WOMEN,
        )
        set_sg_clubs(cls.sg, [cls.club, cls.other_club], actor=None)
        cls.other = Team.objects.create(
            name="Other",
            description="Other Team",
            location="Augsburg",
            club=cls.other_club,
            category=TeamCategory.ADULTS,
        )
        cls.season = Season.objects.create(name="2026", slug="2026")
        cls.league = League.objects.create(name="Liga", slug="liga")
        cls.registration = SeasonLeagueTeam.objects.create(
            season=cls.season, league=cls.league
        )
        cls.registration.teams.add(cls.own, cls.sg, cls.other)

    def setUp(self):
        pin_request_path_caches()

    def test_club_team_queryset_includes_own_and_member_sg_only(self):
        with self.assertNumQueries(1):
            teams = list(club_team_queryset(self.club))
        assert [team.pk for team in teams] == [self.own.pk, self.sg.pk]

    def _game(self, home, away, *, home_score=(7, 0), away_score=(0, 0), pa=True):
        gameday = GamedayFactory(
            season=self.season,
            league=self.league,
            date=date(2026, 6, 1),
        )
        game = Gameinfo.objects.create(
            gameday=gameday,
            scheduled=time(10, 0),
            field=1,
            officials=self.own,
            status=Gameinfo.STATUS_COMPLETED,
        )
        home_pa = sum(away_score) if pa else None
        away_pa = sum(home_score) if pa else None
        game.gameresult_set.create(
            team=home,
            isHome=True,
            fh=home_score[0],
            sh=home_score[1],
            pa=home_pa,
        )
        game.gameresult_set.create(
            team=away,
            isHome=False,
            fh=away_score[0],
            sh=away_score[1],
            pa=away_pa,
        )
        return game

    def test_season_aggregates_early_returns_use_no_queries(self):
        with self.assertNumQueries(0):
            assert season_aggregates([], self.season) == {
                "games_played": 0,
                "wins": 0,
                "losses": 0,
                "ties": 0,
                "points_scored": 0,
                "points_conceded": 0,
            }
            assert season_aggregates([self.own.pk], None)["games_played"] == 0

    def test_season_aggregates_no_results_and_wlt_tie_and_pa_fallback(self):
        with self.assertNumQueries(1):
            assert season_aggregates([self.own.pk], self.season)["games_played"] == 0

        # win for own, tie for own, pa fallback (pa None uses opponent score)
        self._game(self.own, self.other, home_score=(7, 7), away_score=(7, 0))
        self._game(self.own, self.other, home_score=(7, 0), away_score=(0, 7))
        self._game(self.own, self.other, home_score=(7, 0), away_score=(0, 0), pa=False)
        # loss for own
        self._game(self.own, self.other, home_score=(0, 0), away_score=(7, 0))

        with self.assertNumQueries(1):
            stats = season_aggregates([self.own.pk, self.sg.pk], self.season)
        assert stats["games_played"] == 4
        assert stats["wins"] == 2
        assert stats["losses"] == 1
        assert stats["ties"] == 1
        assert stats["points_scored"] == 14 + 7 + 7 + 0
        assert stats["points_conceded"] == 7 + 7 + 0 + 7

    def test_season_aggregates_handles_missing_opponent_row(self):
        gameday = GamedayFactory(
            season=self.season, league=self.league, date=date(2026, 6, 1)
        )
        game = Gameinfo.objects.create(
            gameday=gameday,
            scheduled=time(10, 0),
            field=1,
            officials=self.own,
            status=Gameinfo.STATUS_COMPLETED,
        )
        game.gameresult_set.create(team=self.own, isHome=True, fh=7, sh=0, pa=None)

        with self.assertNumQueries(1):
            stats = season_aggregates([self.own.pk], self.season)
        assert stats["games_played"] == 1
        assert stats["wins"] == 1
        assert stats["points_scored"] == 7
        assert stats["points_conceded"] == 0

    def test_season_aggregates_hides_drafts_when_requested(self):
        draft = GamedayFactory(
            season=self.season,
            league=self.league,
            date=date(2026, 6, 1),
            status=Gameday.STATUS_DRAFT,
        )
        game = Gameinfo.objects.create(
            gameday=draft,
            scheduled=time(10, 0),
            field=1,
            officials=self.own,
            status=Gameinfo.STATUS_COMPLETED,
        )
        game.gameresult_set.create(team=self.own, isHome=True, fh=7, sh=0, pa=0)
        game.gameresult_set.create(team=self.other, isHome=False)

        with self.assertNumQueries(1):
            visible = season_aggregates(
                [self.own.pk], self.season, hide_draft_gamedays=True
            )
        assert visible["games_played"] == 0
        with self.assertNumQueries(1):
            unfiltered = season_aggregates([self.own.pk], self.season)
        assert unfiltered["games_played"] == 1
