"""Association predicate caches: teams_playing cache hit (#3555)."""

from django.test import TestCase

from access import predicates
from access.tests.world import World
from core.authz import Actor


class TeamsPlayingCacheTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()

    def test_second_lookup_uses_the_cached_teams(self):
        actor = Actor()
        with self.assertNumQueries(1):
            first = predicates.teams_playing(actor, self.w.g1)
        assert first == frozenset({self.w.y.pk, self.w.z.pk})
        with self.assertNumQueries(0):
            assert predicates.teams_playing(actor, self.w.g1) == first
