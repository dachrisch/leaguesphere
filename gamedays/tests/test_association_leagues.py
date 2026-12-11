"""``association_league_ids``: the leagues "in" an association (D39, D52).

A league is in an association when its current season, exactly as
``current_season(league)`` picks it, has a team of that association.
"""

from django.test import TestCase

from gamedays.models import Association, League, Season, SeasonLeagueTeam, Team
from gamedays.service.season import association_league_ids, current_season


def team(name, association=None):
    return Team.objects.create(
        name=name, description=name, location="x", association=association
    )


def enrol(season, league, *teams):
    row = SeasonLeagueTeam.objects.create(season=season, league=league)
    row.teams.add(*teams)


class TestAssociationLeagues(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.p = Association.objects.create(abbr="P", name="P")
        cls.q = Association.objects.create(abbr="Q", name="Q")
        cls.old, cls.new = (Season.objects.create(name=n) for n in ("2029", "2030"))
        cls.a, cls.b, cls.c = (League.objects.create(name=n) for n in "ABC")
        p1, p2, q1 = team("p1", cls.p), team("p2", cls.p), team("q1", cls.q)
        enrol(cls.new, cls.a, p1, q1)  # A: P and Q now
        enrol(cls.old, cls.b, p2)  # B: P only in its old season ...
        enrol(cls.new, cls.b, q1)  # ... Q now
        enrol(cls.old, cls.c, p2)  # C: only an old season, which is its current

    def test_current_season_decides(self):
        with self.assertNumQueries(1):
            assert association_league_ids(self.p) == {self.a.pk, self.c.pk}
        with self.assertNumQueries(1):
            assert association_league_ids(self.q.pk) == {self.a.pk, self.b.pk}

    def test_it_agrees_with_current_season(self):
        with self.assertNumQueries(6):  # two per league: the reference rule
            expected = {
                league.pk
                for league in (self.a, self.b, self.c)
                if Team.objects.filter(
                    association=self.p,
                    seasonleagueteam__league=league,
                    seasonleagueteam__season=current_season(league),
                ).exists()
            }
        with self.assertNumQueries(1):
            assert association_league_ids(self.p) == expected

    def test_a_new_season_moves_a_league_out(self):
        newer = Season.objects.create(name="2031")
        enrol(newer, self.c, team("q2", self.q))
        with self.assertNumQueries(1):
            assert association_league_ids(self.p) == {self.a.pk}

    def test_row_order_does_not_matter(self):
        # the newer season's row is stored first: the older one must not win
        d = League.objects.create(name="D")
        enrol(self.new, d, team("q3", self.q))
        enrol(self.old, d, team("p3", self.p))
        with self.assertNumQueries(2):  # one per association
            assert d.pk not in association_league_ids(self.p)
            assert d.pk in association_league_ids(self.q)

    def test_the_query_count_does_not_grow_with_the_leagues(self):
        for i in range(5):
            enrol(self.new, League.objects.create(name=f"L{i}"), team(f"t{i}", self.p))
        with self.assertNumQueries(1):
            assert len(association_league_ids(self.p)) == 7

    def test_no_association_no_league_no_query(self):
        with self.assertNumQueries(0):
            assert association_league_ids(None) == frozenset()
