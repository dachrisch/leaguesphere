"""R6-3: the permission-driven menu adapter (``core.authz.menu.menu_can``).

It lives in ``core`` (the kernel), so its branches are covered by this shard:
the gameday menu tests exercise the wiring, these tests the adapter itself.
"""

from contextlib import contextmanager

from django.contrib.auth.models import AnonymousUser, User
from django.test import RequestFactory, TestCase, override_settings

from access.service.rollout import set_rollout
from core.authz import Actor, authz_scope, port
from core.authz.menu import menu_can
from core.authz.sources import REQUEST_ATTR


@override_settings(AUTHZ_CONTEXT=True)
class TestMenuCan(TestCase):
    @classmethod
    def setUpTestData(cls):
        from access.tests.world import World

        cls.w = World()
        cls.la = cls.w.user_with("menu-la", preset="LEAGUE_ADMIN", league=cls.w.a)
        cls.tm = cls.w.user_with("menu-tm", preset="TEAM_MANAGER", team=cls.w.x)
        cls.plain = User.objects.create_user("menu-plain")

    @contextmanager
    def active(self, actor, league=None):
        request = RequestFactory().get("/")
        request.user = actor.user if actor.user is not None else AnonymousUser()
        with authz_scope(actor, league.pk if league else None):
            setattr(request, REQUEST_ATTR, object())
            yield request

    def test_none_and_flag_off_are_legacy_without_a_lookup(self):
        assert menu_can(None, "gameday.create", legacy=lambda: True) is True
        with self.active(Actor(user=self.plain), self.w.a) as request:
            with override_settings(AUTHZ_CONTEXT=False), self.assertNumQueries(0):
                assert menu_can(request, "gameday.create", legacy=lambda: True) is True

    def test_anonymous_is_legacy_without_a_lookup(self):
        with self.active(Actor(user=AnonymousUser()), self.w.a) as request:
            with self.assertNumQueries(0):
                assert (
                    menu_can(request, "gameday.create", legacy=lambda: False) is False
                )

    def test_an_off_area_is_legacy_after_the_switch_read(self):
        with self.active(Actor(user=self.plain), self.w.a) as request:
            with self.assertNumQueries(1):
                assert menu_can(request, "gameday.create", legacy=lambda: True) is True

    def test_a_league_grant_allows_in_the_active_and_in_an_explicit_league(self):
        set_rollout(league=self.w.a, area="gamedays", mode="on")
        with self.active(self.la, self.w.a) as request:
            with self.assertNumQueries(2):  # rollout + grants, cached for the 2nd
                assert menu_can(request, "team.manage", legacy=lambda: False) is True
                assert (
                    menu_can(
                        request, "team.manage", league=self.w.a, legacy=lambda: False
                    )
                    is True
                )

    def test_a_team_grant_falls_back_when_the_objectless_kernel_refuses(self):
        set_rollout(league=self.w.a, area="rosters", mode="on")
        with self.active(self.tm, self.w.a) as request:
            with self.assertNumQueries(2):
                assert menu_can(request, "roster.edit", legacy=lambda: False) is True

    def test_an_object_the_actor_may_not_edit_is_refused(self):
        set_rollout(league=self.w.a, area="gamedays", mode="on")
        with self.active(Actor(user=self.plain), self.w.a) as request:
            with self.assertNumQueries(2):
                assert (
                    menu_can(
                        request,
                        "gameday.edit",
                        obj=self.w.gd,
                        legacy=lambda: True,
                    )
                    is False
                )

    def test_a_league_grant_of_another_active_league_is_refused(self):
        # A and B both on: the LA of A sees nothing on B's page (D19)
        set_rollout(league=self.w.b, area="gamedays", mode="on")
        with self.active(self.la, self.w.b) as request:
            with self.assertNumQueries(2):
                assert (
                    menu_can(request, "gameday.create", legacy=lambda: False) is False
                )

    def test_a_failing_kernel_decision_is_the_legacy_answer(self):
        # keep the rollout lookup (the mode is *on*), drop the policy so can()
        # raises: the menu falls back to legacy instead of 500ing.
        saved = (port._can, port._scopes_for)
        port._can = port._scopes_for = None
        self.addCleanup(
            lambda: (
                setattr(port, "_can", saved[0]),
                setattr(port, "_scopes_for", saved[1]),
            )
        )
        set_rollout(league=self.w.a, area="gamedays", mode="on")
        with self.active(Actor(user=self.plain), self.w.a) as request:
            with self.assertNumQueries(1), self.assertLogs("authz.menu", "ERROR"):
                assert menu_can(request, "gameday.create", legacy=lambda: True) is True

    def test_an_actor_for_failure_is_the_legacy_answer(self):
        from unittest.mock import patch

        with self.active(Actor(user=self.plain), self.w.a) as request:
            with patch("core.authz.menu.actor_for", side_effect=RuntimeError("boom")):
                with self.assertNumQueries(0), self.assertLogs("authz.menu", "ERROR"):
                    assert (
                        menu_can(request, "gameday.create", legacy=lambda: True) is True
                    )
