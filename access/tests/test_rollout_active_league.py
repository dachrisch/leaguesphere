"""With an object, the rollout mode follows the object's own leagues (R3-2).

The active league (session or token header) used to narrow the object's
leagues before the mode was looked up: a different active league left no
league, so the mode was *off* and the legacy rule decided. Switching the
active league must never send an *on* league's object back to the legacy rule.
"""

from django.test import TestCase

from access.models import SYSTEM, Grant
from access.service import rollout
from access.service.rollout import set_rollout
from access.tests.world import World
from core.authz import OFF, ON, SHADOW, decide, mode_for


class ActiveLeagueBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()
        cls.staff = cls.w.user_with("staffish", preset="TEAM_MANAGER", team=cls.w.z)
        cls.both = cls.w.user_with("both", preset="LEAGUE_ADMIN", league=cls.w.a)
        Grant.objects.grant(
            cls.both.user, preset="LEAGUE_ADMIN", league=cls.w.b, by=SYSTEM
        )


class TestObjectLeagues(ActiveLeagueBase):
    def test_another_active_league_cannot_switch_an_on_league_off(self):
        set_rollout(league=self.w.a, area="gamedays", mode=ON)
        actor = self.w.fresh(self.staff)
        with self.assertNumQueries(1):  # the rollout rows
            mode = rollout.rollout_mode_for(actor, "gameday.edit", self.w.gd, self.w.b)
        assert mode == ON
        # the legacy rule (say, is_staff) would allow; the kernel decides
        with self.assertNumQueries(1):  # the grants; the rows are cached
            assert not decide(
                actor, "gameday.edit", self.w.gd, self.w.b, legacy=lambda: True
            )

    def test_a_league_admin_of_two_leagues_gets_the_objects_mode(self):
        set_rollout(league=self.w.b, area="gamedays", mode=ON)
        actor = self.w.fresh(self.both)
        with self.assertNumQueries(1):
            assert (
                rollout.rollout_mode_for(actor, "gameday.edit", self.w.gd_b, self.w.a)
                == ON
            )
            assert (
                rollout.rollout_mode_for(actor, "gameday.edit", self.w.gd, self.w.b)
                == OFF
            )
        with self.assertNumQueries(1):  # the grants
            assert decide(actor, "gameday.edit", self.w.gd_b, legacy=lambda: False)

    def test_an_object_less_check_still_takes_the_active_league(self):
        set_rollout(league=self.w.b, area="gamedays", mode=ON)
        actor = self.w.fresh(self.staff)
        with self.assertNumQueries(1):
            assert (
                rollout.rollout_mode_for(actor, "gameday.create", None, self.w.b) == ON
            )
            assert (
                rollout.rollout_mode_for(actor, "gameday.create", None, self.w.a) == OFF
            )
            assert rollout.rollout_mode_for(actor, "gameday.create", None, None) == OFF


class TestModeForAgreesWithDecide(ActiveLeagueBase):
    def test_mode_for_names_the_mode_decide_uses(self):
        for mode in (OFF, SHADOW, ON):
            set_rollout(league=self.w.a, area="gamedays", mode=mode)
            actor = self.w.fresh(self.staff)
            with self.assertNumQueries(1):  # the rollout rows, then cached
                assert mode_for(actor, "gameday.edit", self.w.gd, self.w.b) == mode
                assert mode_for(actor, "gameday.create", None, self.w.a) == mode
                assert mode_for(actor, "gameday.create", None, self.w.b) == OFF
            asked = []
            legacy = lambda: asked.append(True) or True  # noqa: E731
            result = decide(actor, "gameday.edit", self.w.gd, self.w.b, legacy=legacy)
            # off and shadow answer with the legacy rule; on never asks it
            assert result is (mode != ON) and bool(asked) is (mode != ON)
