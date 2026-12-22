from django.test import TestCase

from django.db.models import Q

from gamedays.models import League, Season, SeasonLeagueTeam, Team
from gamedays.service.season import (
    current_league_ids,
    current_league_ids_by_team,
    current_season,
    register_season_override,
    teams_currently_in,
    teams_for,
)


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

    def test_current_league_ids_by_team_is_one_query_for_any_number_of_teams(self):
        no_rows = Team.objects.create(name="D", description="d", location="x")
        self.slt(self.s23, self.l3, self.a)
        self.slt(self.s24, self.l1, self.a)
        self.slt(self.s24, self.l2, self.a, self.b)
        self.slt(self.s25, self.l2, self.c)
        with self.assertNumQueries(1):
            mapping = current_league_ids_by_team(
                [self.a.pk, self.b.pk, self.c.pk, no_rows.pk]
            )
        assert mapping == {
            self.a.pk: frozenset({self.l1.pk, self.l2.pk}),
            self.b.pk: frozenset({self.l2.pk}),
            self.c.pk: frozenset({self.l2.pk}),
            no_rows.pk: frozenset(),
        }
        with self.assertNumQueries(0):
            assert current_league_ids_by_team([]) == {}


class TestCurrentSeasonOverride(TestCase):
    """D10 (R4-3): the provider injected from ``league_table``."""

    @classmethod
    def setUpTestData(cls):
        cls.s23 = Season.objects.create(name="2023")
        cls.s25 = Season.objects.create(name="2025")
        cls.s27 = Season.objects.create(name="2027")
        cls.league = League.objects.create(name="L")
        cls.team = Team.objects.create(name="T", description="t", location="x")
        cls.slt(cls.s25, cls.league, cls.team)

    @staticmethod
    def slt(season, league, *teams):
        row = SeasonLeagueTeam.objects.create(season=season, league=league)
        row.teams.add(*teams)

    def tearDown(self):
        # restore the real provider installed by league_table.apps.ready()
        from league_table.apps import _current_season_override

        register_season_override(_current_season_override)

    def test_without_an_override_the_answer_is_the_derived_season(self):
        register_season_override(None)
        with self.assertNumQueries(1):
            assert current_season(self.league) == self.s25

    def test_an_override_newer_than_the_derived_season_wins(self):
        register_season_override(lambda league_id: Q(pk=self.s27.pk))
        with self.assertNumQueries(1):
            assert current_season(self.league) == self.s27

    def test_a_stale_override_never_moves_the_season_back(self):
        register_season_override(lambda league_id: Q(pk=self.s23.pk))
        with self.assertNumQueries(1):
            assert current_season(self.league) == self.s25


class TestTeamsCurrentlyIn(TestCase):
    """D32 (R4-3, for R5-2): one query, the team's newest season decides."""

    @classmethod
    def setUpTestData(cls):
        cls.s23 = Season.objects.create(name="2023")
        cls.s24 = Season.objects.create(name="2024")
        cls.s25 = Season.objects.create(name="2025")
        cls.l1 = League.objects.create(name="L1")
        cls.l2 = League.objects.create(name="L2")
        cls.a = Team.objects.create(name="A", description="a", location="x")
        cls.b = Team.objects.create(name="B", description="b", location="x")
        cls.c = Team.objects.create(name="C", description="c", location="x")

    @staticmethod
    def slt(season, league, *teams):
        row = SeasonLeagueTeam.objects.create(season=season, league=league)
        row.teams.add(*teams)
        return row

    def test_a_moved_team_belongs_to_the_new_league_only(self):
        self.slt(self.s23, self.l1, self.a)
        self.slt(self.s24, self.l2, self.a)
        with self.assertNumQueries(1):
            assert list(teams_currently_in(self.l1)) == []
        with self.assertNumQueries(1):
            assert list(teams_currently_in(self.l2)) == [self.a]

    def test_a_team_that_stayed_belongs_to_its_league(self):
        self.slt(self.s23, self.l1, self.b)
        self.slt(self.s24, self.l1, self.b)
        with self.assertNumQueries(1):
            assert list(teams_currently_in(self.l1)) == [self.b]

    def test_a_team_with_no_row_is_excluded(self):
        self.slt(self.s24, self.l1, self.b)
        with self.assertNumQueries(1):
            assert self.c not in teams_currently_in(self.l1)

    def test_a_league_that_registered_an_empty_newer_season_keeps_its_teams(self):
        self.slt(self.s24, self.l1, self.b)
        self.slt(self.s25, self.l1)  # empty newer season
        with self.assertNumQueries(1):
            assert list(teams_currently_in(self.l1)) == [self.b]

    def test_the_query_does_not_grow_with_the_teams(self):
        row = self.slt(self.s24, self.l1, self.a, self.b, self.c)
        with self.assertNumQueries(1):
            assert len(teams_currently_in(self.l1)) == 3
        extra = [
            Team.objects.create(name=f"T{n}", description=f"t{n}", location="x")
            for n in range(5)
        ]
        row.teams.add(*extra)
        with self.assertNumQueries(1):
            assert len(teams_currently_in(self.l1)) == 8
