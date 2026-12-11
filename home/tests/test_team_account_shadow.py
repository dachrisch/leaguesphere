"""The team-account fallback compares ``roster.read`` on the team (R2-5)."""

from django.contrib.auth.models import AnonymousUser, User
from django.test import TestCase

from access import shadow
from access.service.rollout import set_rollout
from access.tests.world import World
from core.authz import ON, SHADOW
from home.service.home_service import team_for_user
from league_manager.chat_agent.data_access import _can_read_names


class TestTeamAccount(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()

    def setUp(self):
        shadow.flush()

    def account(self, name=None):
        return User.objects.create_user(name or self.w.x.name)

    def test_anonymous_has_no_team(self):
        with self.assertNumQueries(0):
            assert team_for_user(AnonymousUser()) is None

    def test_no_team_named_like_the_user(self):
        user = self.account("nobody")
        with self.assertNumQueries(3):  # profile, rollout rows, team by name
            assert team_for_user(user) is None

    def test_off_returns_the_team_for_one_more_query(self):
        user = self.account()
        with self.assertNumQueries(3):  # profile, team by name, rollout rows
            assert team_for_user(user) == self.w.x

    def test_shadow_returns_the_team_and_logs_a_narrowing(self):
        set_rollout(league="all", area="all", mode=SHADOW)
        user = self.account()
        with self.assertNumQueries(5):  # + the team's current leagues, grants
            with self.assertLogs("authz.shadow", "WARNING") as logs:
                assert team_for_user(user) == self.w.x
        assert "kind=narrowing" in logs.output[0]
        assert "action=roster.read" in logs.output[0]

    def test_on_without_a_grant_has_no_team(self):
        set_rollout(league="all", area="rosters", mode=ON)
        user = self.account()
        with self.assertNumQueries(5):
            assert team_for_user(user) is None

    def test_the_chat_shares_the_users_actor(self):
        set_rollout(league="all", area="all", mode=SHADOW)
        user = self.account()
        with self.assertNumQueries(5):
            with self.assertLogs("authz.shadow", "WARNING"):
                team = team_for_user(user)
        with self.assertNumQueries(0):  # rows, leagues and grants are cached
            with self.assertLogs("authz.shadow", "WARNING") as logs:
                assert _can_read_names(user, team) is True
        assert "action=roster.read" in logs.output[0]
