from django.test import TestCase

from access import predicates as p
from access.tests.world import World
from core.authz import Actor
from gamedays.models import Club, Season, SeasonLeagueTeam, Team


class PredicateTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()

    # query-assertion-exempt: predicate truth table; caching cost asserted in test_current_leagues_and_plays_in_are_cached_per_actor
    def test_league_ids_of_each_object(self):
        w, actor = self.w, Actor()
        assert p.league_ids_of(actor, w.a) == {w.a.pk}
        assert p.league_ids_of(actor, w.gd) == {w.a.pk}
        assert p.league_ids_of(actor, w.g_b) == {w.b.pk}
        assert p.league_ids_of(actor, w.x) == {w.a.pk}
        assert p.league_ids_of(actor, None) == frozenset()
        assert p.league_ids_of(actor, w.x, league=w.a) == {w.a.pk}
        # an explicit league never widens beyond the object's own
        assert p.league_ids_of(actor, w.x, league=w.b) == frozenset()
        assert p.league_ids_of(actor, w.gd, league=w.b) == frozenset()
        assert p.league_ids_of(actor, object(), league=w.b) == frozenset()
        # with no object, the explicit league stands for itself
        assert p.league_ids_of(actor, None, league=w.b.pk) == {w.b.pk}

    # query-assertion-exempt: predicate truth table; caching cost asserted in test_current_leagues_and_plays_in_are_cached_per_actor
    def test_league_ids_of_a_club_follow_its_teams_current_seasons(self):
        w, actor = self.w, Actor()
        club = Club.objects.create(name="Club A")
        new_team = Team.objects.create(
            name="Club A New", description="Club A New", location="x", club=club
        )
        SeasonLeagueTeam.objects.get(season=w.season, league=w.a).teams.add(new_team)
        older = Season.objects.create(name="2029")
        older_row = SeasonLeagueTeam.objects.create(season=older, league=w.b)
        older_row.teams.add(new_team)

        with self.assertNumQueries(1):
            assert p.league_ids_of(actor, club) == {w.a.pk}
            assert p.league_ids_of(actor, club) == {w.a.pk}

        empty_club = Club.objects.create(name="Empty Club")
        assert p.league_ids_of(actor, empty_club) == frozenset()

    # query-assertion-exempt: predicate truth table; caching cost asserted in test_current_leagues_and_plays_in_are_cached_per_actor
    def test_team_of_and_officiating_team(self):
        w = self.w
        assert p.team_of(w.x) == w.x.pk and p.team_of(w.g1) is None
        assert p.officiating_team(w.g1) == w.x.pk and p.officiating_team(w.x) is None

    # query-assertion-exempt: predicate truth table; caching cost asserted in test_current_leagues_and_plays_in_are_cached_per_actor
    def test_gameday_of(self):
        w = self.w
        assert p.gameday_of(w.gd) is w.gd
        assert p.gameday_of(w.g1) == w.gd
        assert p.gameday_of(w.x) is None

    def test_current_leagues_and_plays_in_are_cached_per_actor(self):
        w, actor = self.w, Actor()
        with self.assertNumQueries(2):
            assert p.current_leagues(actor, w.x.pk) == {w.a.pk}
            assert p.current_leagues(actor, w.x.pk) == {w.a.pk}
            assert p.plays_in(actor, w.g1, w.y.pk)
            assert p.plays_in(actor, w.g1, w.y.pk)
        assert not p.plays_in(actor, w.g1, w.x.pk)

    # query-assertion-exempt: predicate truth table; caching cost asserted in test_current_leagues_and_plays_in_are_cached_per_actor
    def test_is_signed_up_official_needs_an_official_and_a_gameday(self):
        w = self.w
        assert not p.is_signed_up_official(Actor(), w.g1)
        assert not p.is_signed_up_official(Actor(official_id=w.official.pk), w.x)

    # query-assertion-exempt: predicate truth table; caching cost asserted in test_current_leagues_and_plays_in_are_cached_per_actor
    def test_is_author_needs_a_user(self):
        w = self.w
        assert not p.is_author(Actor(), w.gd)
        assert not p.is_author(Actor(user=w.author), w.x)
