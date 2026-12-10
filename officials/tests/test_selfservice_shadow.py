"""The self-service staff test compares ``officials.manage`` (R2-5)."""

from django.contrib.auth.models import User
from django.test import RequestFactory, TestCase

from access import shadow
from access.service.rollout import set_rollout
from access.tests.world import World
from core.authz import SHADOW
from officials.selfservice.policy import can_edit_official, is_officials_staff


class TestOfficialsStaff(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()
        cls.staff = User.objects.create_user("staff", is_staff=True)
        cls.oc = cls.w.user_with("oc", preset="OFFICIALS_COORDINATOR").user

    def setUp(self):
        shadow.flush()

    def request(self, user):
        request = RequestFactory().get("/")
        request.user = user
        request.session = {}
        return request

    def test_off_costs_the_rollout_rows_only(self):
        with self.assertNumQueries(1):
            assert is_officials_staff(self.request(self.staff)) is True

    def test_shadow_logs_both_directions_and_keeps_legacy(self):
        set_rollout(league="all", area="all", mode=SHADOW)
        with self.assertNumQueries(2):  # rows, grants
            with self.assertLogs("authz.shadow", "WARNING") as logs:
                assert is_officials_staff(self.request(self.staff)) is True
        assert "kind=narrowing" in logs.output[0]
        assert (
            "league=sys area=officials-dept action=officials.manage" in logs.output[0]
        )
        with self.assertNumQueries(2):
            with self.assertLogs("authz.shadow", "WARNING") as logs:
                assert can_edit_official(self.request(self.oc), 1) is False
        assert "kind=widening intended=D38" in logs.output[0]
