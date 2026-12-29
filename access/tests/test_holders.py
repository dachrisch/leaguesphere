from unittest import mock

from django.contrib.auth.models import User
from django.test import TestCase, override_settings

from access.models import SYSTEM, Grant
from access.service.holders import _closer_holders, _system_admins
from access.service.rollout import set_rollout
from access.tests.world import World
from core.authz import holders_of, port


@override_settings(AUTHZ_CONTEXT=True)
class HoldersOfTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()
        cls.la = User.objects.create_user("la")
        Grant.objects.grant(cls.la, preset="LEAGUE_ADMIN", league=cls.w.a, by=SYSTEM)
        cls.tm = User.objects.create_user("tm")
        Grant.objects.grant(cls.tm, preset="TEAM_MANAGER", team=cls.w.x, by=SYSTEM)
        cls.sa = User.objects.create_user("sa")
        Grant.objects.grant(cls.sa, preset="SYSTEM_ADMIN", by=SYSTEM)
        cls.staff = User.objects.create_user("staff", is_staff=True)
        cls.inactive = User.objects.create_user(
            "inactive", is_active=False, is_staff=True
        )
        Grant.objects.grant(
            cls.inactive, preset="LEAGUE_ADMIN", league=cls.w.a, by=SYSTEM
        )

    def legacy(self):
        return User.objects.filter(is_active=True, is_staff=True)

    def test_off_and_shadow_return_the_legacy_queryset(self):
        set_rollout(league=self.w.a, area="rosters", mode="off")
        with self.assertNumQueries(1):
            found = holders_of("transfer.approve", league=self.w.a, legacy=self.legacy)
        self.assertEqual(list(found.values_list("username", flat=True)), ["staff"])
        set_rollout(league=self.w.a, area="rosters", mode="shadow")
        with self.assertNumQueries(1):
            found = holders_of("transfer.approve", league=self.w.a, legacy=self.legacy)
        self.assertEqual(list(found.values_list("username", flat=True)), ["staff"])

    def test_on_returns_league_holders_not_system_admins_or_team_holders(self):
        set_rollout(league=self.w.a, area="rosters", mode="on")
        with self.assertNumQueries(3):
            found = list(
                holders_of("transfer.approve", league=self.w.a, legacy=self.legacy)
            )
        self.assertEqual([u.username for u in found], ["la"])

    def test_escalates_to_system_admins_when_nobody_closer_holds_it(self):
        set_rollout(league=self.w.b, area="rosters", mode="on")
        with self.assertNumQueries(4):
            found = list(
                holders_of("transfer.approve", league=self.w.b, legacy=self.legacy)
            )
        self.assertEqual([u.username for u in found], ["sa"])

    def test_a_gameday_object_uses_its_league(self):
        set_rollout(league=self.w.a, area="gamedays", mode="on")
        with self.assertNumQueries(3):
            found = list(holders_of("gameday.edit", obj=self.w.gd, legacy=self.legacy))
        self.assertEqual([u.username for u in found], ["la"])

    def test_query_count_does_not_grow_with_the_number_of_holders(self):
        set_rollout(league=self.w.a, area="rosters", mode="on")
        extra = [User.objects.create_user(f"la{i}") for i in range(8)]
        for user in extra:
            Grant.objects.grant(user, preset="LEAGUE_ADMIN", league=self.w.a, by=SYSTEM)
        with self.assertNumQueries(3):
            found = list(
                holders_of("transfer.approve", league=self.w.a, legacy=self.legacy)
            )
        self.assertEqual(len(found), 9)

    def test_platform_action_only_has_system_admins(self):
        set_rollout(league="platform", area="misc", mode="on")
        with self.assertNumQueries(4):
            found = list(
                holders_of("analytics.read", league=self.w.a, legacy=self.legacy)
            )
        self.assertEqual([u.username for u in found], ["sa"])

    def test_holder_helper_edge_cases(self):
        with self.assertNumQueries(0):
            self.assertEqual(_closer_holders("transfer.approve", []), [])
            self.assertEqual(_system_admins("unknown.action"), [])

    def test_holders_of_without_registered_resolver_raises(self):
        with mock.patch.object(port, "_holders", None):
            with self.assertNumQueries(0):
                with self.assertRaises(port.PolicyNotRegistered):
                    port.holders_of("transfer.approve", legacy=self.legacy)
