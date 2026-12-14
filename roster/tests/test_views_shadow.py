"""The roster write gates compare their own action, not ``roster.read`` (R2-5).

Moved from ``passcheck/tests`` in Phase R2 with the views it tests.
``PermissionHelper.has_staff_or_user_permission`` answers with the legacy rule
(staff or the team account) at all three, and *shadow* compares the write the
view guards: with ``rosters`` *on*, a ``roster.read`` grant must not pass them.
"""

from django.contrib.auth.models import User
from django.test import RequestFactory, TestCase

from access import shadow
from access.service.rollout import set_rollout
from access.tests.world import World
from core.authz import SHADOW
from roster.models import PlayerlistTransfer
from roster.tests.setup_factories.db_setup_roster import DbSetupRoster
from roster.views import (
    PlayerlistDeleteView,
    PlayerlistTransferView,
    PlayerlistUpdateView,
)


class TestRosterWriteGates(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()
        cls.staff = User.objects.create_user("staff", is_staff=True)
        _, cls.player, _, _ = DbSetupRoster.create_playerlist_for_team(cls.w.x)

    def setUp(self):
        shadow.flush()
        set_rollout(league="all", area="all", mode=SHADOW)

    def gate(self, cls, queries):
        request = RequestFactory().get("/")
        request.user = self.staff
        view = cls()
        view.setup(request, pk=self.player.pk)
        with self.assertNumQueries(queries):
            with self.assertLogs("authz.shadow", "WARNING") as logs:
                assert view.test_func() is True  # staff: the legacy answer
        return logs.output[0]

    # query-assertion-exempt: the budget is asserted in gate()
    def test_update_compares_roster_edit(self):
        # player, rows, team, its current leagues, grants
        line = self.gate(PlayerlistUpdateView, 5)
        assert "kind=narrowing" in line and "action=roster.edit" in line

    # query-assertion-exempt: the budget is asserted in gate()
    def test_delete_compares_roster_edit(self):
        line = self.gate(PlayerlistDeleteView, 5)
        assert "action=roster.edit" in line

    # query-assertion-exempt: the budget is asserted in gate()
    def test_transfer_compares_transfer_approve(self):
        # + the approved-transfer check the gate runs first
        line = self.gate(PlayerlistTransferView, 6)
        assert "action=transfer.approve" in line

    def test_an_approved_transfer_no_longer_refuses_the_form(self):
        # Plan Phase 3: the old approved-transfer block is gone; the completed
        # transfer closed the row (left_on), which the service checks.
        PlayerlistTransfer.objects.create(
            current_team=self.player, new_team=self.w.y, status="approved"
        )
        request = RequestFactory().get("/")
        request.user = self.staff
        view = PlayerlistTransferView()
        view.setup(request, pk=self.player.pk)
        with self.assertNumQueries(6):
            assert view.test_func() is True
