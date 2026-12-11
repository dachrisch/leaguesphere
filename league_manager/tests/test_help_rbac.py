"""The staff-only help topic follows ``dbaccess.request`` (R3-9), in the help
pages and the chat's help search; while the switch is off, ``is_staff``."""

from django.contrib.auth.models import AnonymousUser, User
from django.test import TestCase

from access.service.rollout import set_rollout
from access.tests.world import World
from core.authz import ON
from league_manager.chat_agent.help_tools import search_help_topics
from league_manager.help.registry import HELP_TOPICS, visible_to

STAFF_TOPIC = next(topic for topic in HELP_TOPICS if topic.staff_only)


class TestHelpVisibility(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()
        cls.sa_user = cls.w.user_with("sa", preset="SYSTEM_ADMIN").user
        cls.staff_user = User.objects.create_user("staff", is_staff=True)

    def fresh(self, user):
        return User.objects.get(pk=user.pk)  # a new request: no cached actor

    def test_every_staff_only_topic_names_its_action(self):
        with self.assertNumQueries(0):
            assert all(t.action for t in HELP_TOPICS if t.staff_only)

    def test_off_staff_sees_it(self):
        staff, sa = self.fresh(self.staff_user), self.fresh(self.sa_user)
        with self.assertNumQueries(1):  # the rollout rows, once per request
            assert visible_to(STAFF_TOPIC, staff) is True
            assert visible_to(STAFF_TOPIC, staff) is True  # one decision
        assert visible_to(STAFF_TOPIC, sa) is False

    def test_on_the_system_admin_sees_it_and_staff_alone_does_not(self):
        set_rollout(league="platform", area="misc", mode=ON)
        staff, sa = self.fresh(self.staff_user), self.fresh(self.sa_user)
        with self.assertNumQueries(2):  # the rollout rows, the grants
            assert visible_to(STAFF_TOPIC, sa) is True
        assert visible_to(STAFF_TOPIC, staff) is False
        slugs = {hit["slug"] for hit in search_help_topics("datenbankzugang", sa)}
        assert STAFF_TOPIC.slug in slugs
        hidden = search_help_topics("datenbankzugang", self.fresh(self.staff_user))
        assert STAFF_TOPIC.slug not in {hit["slug"] for hit in hidden}

    def test_the_anonymous_never_see_it_and_cost_no_query(self):
        with self.assertNumQueries(0):
            assert visible_to(STAFF_TOPIC, AnonymousUser()) is False
            assert visible_to(STAFF_TOPIC, None) is False
