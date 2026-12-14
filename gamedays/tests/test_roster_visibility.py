"""R5-2: the roster visibility rule, pinned in the app that owns it.

``gamedays.service.roster_visibility.visible_team_ids`` is imported by both
siblings (``passcheck`` for the verification table, ``roster`` for the roster
tables), so its rule is tested here; the queryset wiring is tested next to the
models. World: league A holds X and Y, league B holds Z, all in season 2030.
"""

from django.contrib.auth.models import User
from django.test import TestCase

from access.models import SYSTEM, Grant
from access.tests.world import World
from core.authz import Actor
from gamedays.service.roster_visibility import visible_team_ids


class VisibleTeamIdsTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()
        w = cls.w
        cls.tm_x = w.user_with("vis-tm-x", preset="TEAM_MANAGER", team=w.x)
        cls.la_a = w.user_with("vis-la-a", preset="LEAGUE_ADMIN", league=w.a)
        cls.sa = w.user_with("vis-sa", preset="SYSTEM_ADMIN")
        cls.nobody = Actor(user=User.objects.create_user("vis-nobody"))

    def test_a_platform_grant_sees_every_team(self):
        with self.assertNumQueries(1):
            assert visible_team_ids(self.sa) is None

    def test_a_team_grant_sees_its_own_team(self):
        with self.assertNumQueries(1):
            assert visible_team_ids(self.tm_x) == frozenset({self.w.x.pk})

    def test_a_league_grant_sees_the_leagues_current_teams(self):
        with self.assertNumQueries(2):
            assert visible_team_ids(self.la_a) == frozenset({self.w.x.pk, self.w.y.pk})

    def test_an_actor_without_a_grant_sees_nothing(self):
        with self.assertNumQueries(1):
            assert visible_team_ids(self.nobody) == frozenset()
        # an anonymous actor has no grants to look up
        with self.assertNumQueries(0):
            assert visible_team_ids(Actor()) == frozenset()

    def test_a_moodle_only_referee_sees_nothing(self):
        # the derived referee right is a pass-check right, not a roster one, and
        # an official actor holds no roster grant: nothing to look up
        with self.assertNumQueries(0):
            assert (
                visible_team_ids(Actor(official_id=self.w.official.pk)) == frozenset()
            )

    def test_the_cost_follows_the_grants_leagues(self):
        actor = self.w.user_with("vis-la-ab", preset="LEAGUE_ADMIN", league=self.w.a)
        Grant.objects.grant(
            actor.user, preset="LEAGUE_ADMIN", league=self.w.b, by=SYSTEM
        )
        # one grants query, then one current-league query per league
        with self.assertNumQueries(3):
            ids = visible_team_ids(self.w.fresh(actor))
        assert {self.w.x.pk, self.w.y.pk, self.w.z.pk} <= ids
