"""R4-6: the Django admin needs an active SYSTEM_ADMIN grant.

With the platform area ``admin`` *on*, ``/admin/`` opens only for an active
``SYSTEM_ADMIN``; with it *off*, exactly today's ``is_staff`` rule decides. The
area cannot be switched on with fewer than two active system admins, judged on
the state the change would leave — and the break-glass ``set_rollout`` command
still works when nobody can open the admin.
"""

from io import StringIO

from django.contrib.auth.models import User
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from django.urls import reverse

from access.models import SYSTEM, Grant, LeagueRollout
from access.service.rollout import RolloutError, active_system_admins, set_rollout
from access.tests.world import World


class AdminGateBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()
        cls.staff = User.objects.create_user("staff", is_staff=True)
        cls.plain = User.objects.create_user("plain")

    def two_system_admins(self, staff=False):
        one = User.objects.create_user("sys-one", is_staff=staff)
        two = User.objects.create_user("sys-two", is_staff=staff)
        Grant.objects.grant(one, preset="SYSTEM_ADMIN", by=SYSTEM)
        Grant.objects.grant(two, preset="SYSTEM_ADMIN", by=SYSTEM)
        return one, two

    def admin_mode(self):
        return LeagueRollout.objects.get(scope_key="sys", area="admin").mode


class GateTest(AdminGateBase):
    def test_with_the_area_off_todays_staff_rule_decides(self):
        self.client.force_login(self.staff)
        self.client.get("/admin/login/")  # warm the process-wide caches
        with self.assertNumQueries(7):
            response = self.client.get("/admin/")
        assert response.status_code == 200

    def test_with_the_area_off_a_non_staff_user_is_out(self):
        self.client.force_login(self.plain)
        self.client.get("/admin/login/")  # warm
        with self.assertNumQueries(3):
            response = self.client.get("/admin/")
        assert response.status_code == 302
        assert response["Location"].startswith("/admin/login/")

    def test_with_the_area_on_a_staff_user_without_the_grant_gets_the_login(self):
        self.two_system_admins()
        set_rollout(league="platform", area="admin", mode="on")
        self.client.force_login(self.staff)
        self.client.get("/admin/login/")  # warm
        with self.assertNumQueries(4):
            response = self.client.get("/admin/")
        assert response.status_code == 302
        assert response["Location"].startswith("/admin/login/")
        login = self.client.get(response["Location"])
        assert login.status_code == 200

    def test_with_the_area_on_a_system_admin_without_is_staff_gets_in(self):
        one, _two = self.two_system_admins()
        set_rollout(league="platform", area="admin", mode="on")
        assert not one.is_staff
        self.client.force_login(one)
        self.client.get("/admin/login/")  # warm
        with self.assertNumQueries(8):
            response = self.client.get("/admin/")
        assert response.status_code == 200

    def test_an_inactive_system_admin_stays_out(self):
        one, _two = self.two_system_admins()
        set_rollout(league="platform", area="admin", mode="on")
        one.is_active = False
        one.save(update_fields=["is_active"])
        self.client.force_login(one)  # the session exists as it would mid-session
        self.client.get("/admin/login/")  # warm
        with self.assertNumQueries(2):
            response = self.client.get("/admin/")
        assert response.status_code == 302


class SwitchGuardTest(AdminGateBase):
    # query-assertion-exempt: rule outcome; the command's query cost is measured in test_the_command_turns_the_area_on_when_nobody_can_open_the_admin
    def test_turning_the_area_on_with_one_system_admin_is_refused(self):
        only = User.objects.create_user("only")
        Grant.objects.grant(only, preset="SYSTEM_ADMIN", by=SYSTEM)
        with self.assertRaises(RolloutError):
            set_rollout(league="platform", area="admin", mode="on")
        assert self.admin_mode() == "off"

    # query-assertion-exempt: rule outcome; the guard and write costs are measured in test_the_command_turns_the_area_on_when_nobody_can_open_the_admin
    def test_turning_the_area_on_with_two_is_allowed(self):
        self.two_system_admins()
        changed = set_rollout(league="platform", area="admin", mode="on")
        assert [row.area for row in changed] == ["admin"]
        assert self.admin_mode() == "on"

    # query-assertion-exempt: rule outcome; active_system_admins is one query, pinned in this test
    def test_an_inactive_grant_does_not_count(self):
        one, two = self.two_system_admins()
        two.is_active = False
        two.save(update_fields=["is_active"])
        assert active_system_admins() == 1
        with self.assertRaises(RolloutError):
            set_rollout(league="platform", area="admin", mode="on")

    def test_unrelated_rollouts_are_not_blocked_by_the_guard(self):
        with self.assertNumQueries(8):
            changed = set_rollout(league="platform", area="misc", mode="on")
        assert [row.area for row in changed] == ["misc"]

    # query-assertion-exempt: rule outcome; revoke and rollout costs are not the page budget
    def test_a_revoke_to_one_while_admin_is_on_does_not_block_rollouts(self):
        one, two = self.two_system_admins()
        set_rollout(league="platform", area="admin", mode="on")
        row = Grant.objects.get(user=two, preset="SYSTEM_ADMIN")
        Grant.objects.revoke(row, by=SYSTEM)
        assert active_system_admins() == 1
        # the area is already on: no transition, so nothing is refused
        assert set_rollout(league="platform", area="admin", mode="on") == []
        assert set_rollout(league=self.w.a, area="gamedays", mode="on")

    def test_the_command_turns_the_area_on_when_nobody_can_open_the_admin(self):
        # two system admins who are not staff: with the area off, today's
        # is_staff rule keeps them out; the break-glass command still switches
        self.two_system_admins()
        out = StringIO()
        with self.assertNumQueries(9):
            call_command(
                "set_rollout",
                league="platform",
                area="admin",
                mode="on",
                stdout=out,
            )
        assert "1 row(s) set to on" in out.getvalue()
        assert self.admin_mode() == "on"

    # query-assertion-exempt: rule outcome; the command's query cost is measured in test_the_command_turns_the_area_on_when_nobody_can_open_the_admin
    def test_the_command_reports_the_refusal(self):
        only = User.objects.create_user("only")
        Grant.objects.grant(only, preset="SYSTEM_ADMIN", by=SYSTEM)
        with self.assertRaises(CommandError):
            call_command(
                "set_rollout",
                league="platform",
                area="admin",
                mode="on",
                stdout=StringIO(),
            )
        assert self.admin_mode() == "off"


class ReversalTest(AdminGateBase):
    """Back to *off* is always possible: it is the rollback."""

    # query-assertion-exempt: rule outcome; switching off is a plain rollout write
    def test_the_area_can_be_switched_off_without_a_system_admin(self):
        one, two = self.two_system_admins()
        set_rollout(league="platform", area="admin", mode="on")
        for user in (one, two):
            user.is_active = False
            user.save(update_fields=["is_active"])
        changed = set_rollout(league="platform", area="admin", mode="off")
        assert [row.area for row in changed] == ["admin"]
        assert self.admin_mode() == "off"
