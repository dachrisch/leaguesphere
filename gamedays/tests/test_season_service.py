from django.test import TestCase

from gamedays.models import League, Season, SeasonLeagueTeam, Team
from gamedays.service.season import current_league_ids, current_season, teams_for


class TestSeasonService(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.s23 = Season.objects.create(name="2023")
        cls.s24 = Season.objects.create(name="2024")
        cls.s25 = Season.objects.create(name="2025")
        cls.l1 = League.objects.create(name="L1")
        cls.l2 = League.objects.create(name="L2")
        cls.l3 = League.objects.create(name="L3")
        cls.a = Team.objects.create(name="A", description="a", location="x")
        cls.b = Team.objects.create(name="B", description="b", location="x")
        cls.c = Team.objects.create(name="C", description="c", location="x")

    def slt(self, season, league, *teams):
        row = SeasonLeagueTeam.objects.create(season=season, league=league)
        row.teams.add(*teams)
        return row

    def test_current_season_is_newest_with_a_row_for_the_league(self):
        self.slt(self.s23, self.l1, self.a)
        self.slt(self.s24, self.l1, self.a)
        self.slt(self.s25, self.l2, self.a)  # newest season, other league
        with self.assertNumQueries(1):
            assert current_season(self.l1) == self.s24
        assert current_season(self.l2.pk) == self.s25

    def test_current_season_none_without_rows(self):
        with self.assertNumQueries(1):
            assert current_season(self.l3) is None

    def test_teams_for_league_and_season(self):
        self.slt(self.s24, self.l1, self.a, self.b)
        self.slt(self.s24, self.l2, self.c)
        self.slt(self.s23, self.l1, self.c)
        with self.assertNumQueries(1):
            names = sorted(t.name for t in teams_for(self.l1, self.s24))
        assert names == ["A", "B"]
        assert list(teams_for(self.l1.pk, self.s23.pk)) == [self.c]

    def test_duplicate_slt_rows_give_the_union_once(self):
        self.slt(self.s24, self.l1, self.a, self.b)
        self.slt(self.s24, self.l1, self.a, self.c)
        with self.assertNumQueries(1):
            names = sorted(t.name for t in teams_for(self.l1, self.s24))
        assert names == ["A", "B", "C"]
        assert current_season(self.l1) == self.s24

    def test_team_that_changed_leagues_has_rights_only_in_the_new_one(self):
        self.slt(self.s23, self.l1, self.a)
        self.slt(self.s24, self.l2, self.a)
        with self.assertNumQueries(1):
            assert current_league_ids(self.a) == {self.l2.pk}
        assert self.a not in teams_for(self.l1, current_season(self.l2))
        assert current_league_ids(self.a.pk) == {self.l2.pk}

    def test_team_in_two_leagues_in_its_newest_season_has_both(self):
        self.slt(self.s24, self.l1, self.a)
        self.slt(self.s24, self.l2, self.a)
        self.slt(self.s23, self.l3, self.a)
        with self.assertNumQueries(1):
            assert current_league_ids(self.a) == {self.l1.pk, self.l2.pk}

    def test_team_without_a_row_has_no_league(self):
        with self.assertNumQueries(1):
            assert current_league_ids(self.b) == frozenset()

    def test_old_league_without_the_new_season_still_lists_the_moved_team(self):
        # D32 trap: teams_for alone is not a rights check; current_league_ids is
        self.slt(self.s23, self.l1, self.a)
        self.slt(self.s24, self.l2, self.a)
        with self.assertNumQueries(3):
            assert self.a in teams_for(self.l1, current_season(self.l1))
            assert self.l1.pk not in current_league_ids(self.a)

    def test_an_empty_slt_row_makes_the_season_current_but_adds_no_team(self):
        self.slt(self.s23, self.l1, self.a)
        self.slt(self.s24, self.l1)  # no teams yet
        with self.assertNumQueries(2):
            assert current_season(self.l1) == self.s24
            assert list(teams_for(self.l1, self.s24)) == []
        assert current_league_ids(self.a) == {self.l1.pk}
