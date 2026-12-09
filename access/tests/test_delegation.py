"""R66: every escalation path is denied; the legitimate ones pass."""

import pytest
from django.contrib.auth.models import User
from django.test import TestCase

from access.models import SYSTEM, Grant, RoleAudit
from access.policy import DelegationError
from access.tests.world import World
from gamedays.models import Team


class DelegationTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()

    def setUp(self):
        w = self.w
        self.sa = User.objects.create_user("sa")
        Grant.objects.grant(self.sa, preset="SYSTEM_ADMIN", by=SYSTEM)
        self.la = User.objects.create_user("la")
        Grant.objects.grant(self.la, preset="LEAGUE_ADMIN", league=w.a, by=SYSTEM)
        self.tm = User.objects.create_user("tm")
        Grant.objects.grant(self.tm, preset="TEAM_MANAGER", team=w.x, by=SYSTEM)
        self.target = User.objects.create_user("target")

    def ok(self, by, **kw):
        grant, created = Grant.objects.grant(self.target, by=by, **kw)
        assert created
        return grant

    def denied(self, by, **kw):
        before = Grant.objects.filter(user=self.target).count()
        with pytest.raises(DelegationError):
            Grant.objects.grant(self.target, by=by, **kw)
        assert Grant.objects.filter(user=self.target).count() == before

    # query-assertion-exempt: R66 rule outcome; per-call cost is asserted in test_grant.py and test_policy.py budget tests
    def test_allowed_paths(self):
        w = self.w
        self.ok(self.sa, preset="SYSTEM_ADMIN")
        self.ok(self.sa, preset="LEAGUE_ADMIN", league=w.b)
        self.ok(self.sa, preset="OFFICIALS_COORDINATOR")
        self.ok(self.la, preset="LEAGUE_ADMIN", league=w.a)
        self.ok(self.la, preset="TEAM_MANAGER", team=w.y)
        self.ok(self.la, preset="SCOREKEEPER", team=w.y)
        self.ok(self.la, action="game.score", league=w.a)
        self.ok(self.tm, preset="TEAM_MANAGER", team=w.x)  # a co-TM
        self.ok(self.tm, preset="SCOREKEEPER", team=w.x)
        self.ok(self.tm, action="roster.edit", team=w.x)

    # query-assertion-exempt: R66 rule outcome; per-call cost is asserted in test_grant.py and test_policy.py budget tests
    def test_audit_names_the_grantor(self):
        self.ok(self.la, preset="SCOREKEEPER", team=self.w.x)
        a = RoleAudit.objects.filter(subject=self.target).get()
        assert a.actor_id == self.la.pk

    # query-assertion-exempt: R66 rule outcome; per-call cost is asserted in test_grant.py and test_policy.py budget tests
    def test_self_grant_refused(self):
        w = self.w
        for who, kw in (
            (self.sa, dict(action="game.score", league=w.a)),
            (self.la, dict(action="roster.edit", league=w.a)),
            (self.tm, dict(preset="SCOREKEEPER", team=w.x)),
        ):
            with pytest.raises(DelegationError):
                Grant.objects.grant(who, by=who, **kw)

    # query-assertion-exempt: R66 rule outcome; per-call cost is asserted in test_grant.py and test_policy.py budget tests
    def test_other_league_refused(self):
        w = self.w
        self.denied(self.la, preset="LEAGUE_ADMIN", league=w.b)
        self.denied(self.la, preset="TEAM_MANAGER", team=w.z)
        self.denied(self.la, action="game.score", league=w.b)

    # query-assertion-exempt: R66 rule outcome; per-call cost is asserted in test_grant.py and test_policy.py budget tests
    def test_team_not_in_the_current_season_of_any_league_refused(self):
        lonely = Team.objects.create(name="W", description="w", location="x")
        self.denied(self.la, preset="TEAM_MANAGER", team=lonely)
        self.denied(self.sa, preset="TEAM_MANAGER", team=lonely)

    # query-assertion-exempt: R66 rule outcome; per-call cost is asserted in test_grant.py and test_policy.py budget tests
    def test_other_team_refused(self):
        w = self.w
        self.denied(self.tm, preset="TEAM_MANAGER", team=w.y)
        self.denied(self.tm, preset="SCOREKEEPER", team=w.z)

    # query-assertion-exempt: R66 rule outcome; per-call cost is asserted in test_grant.py and test_policy.py budget tests
    def test_escalation_to_league_or_system_refused(self):
        w = self.w
        self.denied(self.tm, preset="LEAGUE_ADMIN", league=w.a)
        self.denied(self.tm, action="gameday.edit", league=w.a)
        self.denied(self.la, preset="SYSTEM_ADMIN")
        self.denied(self.la, preset="OFFICIALS_COORDINATOR")
        self.denied(self.la, action="league.create")

    # query-assertion-exempt: R66 rule outcome; per-call cost is asserted in test_grant.py and test_policy.py budget tests
    def test_superset_of_own_actions_refused(self):
        w = self.w
        partial = User.objects.create_user("partial")
        Grant.objects.grant(partial, action="people.manage", league=w.a, by=SYSTEM)
        Grant.objects.grant(partial, action="roster.edit", league=w.a, by=SYSTEM)
        self.ok(partial, action="roster.edit", team=w.x)  # held and covered
        self.denied(
            partial, preset="TEAM_MANAGER", team=w.x
        )  # holds only two of its actions
        self.denied(partial, action="gameday.edit", league=w.a)
        self.denied(
            partial, preset="LEAGUE_ADMIN", league=w.a
        )  # a preset only from an admin

    # query-assertion-exempt: R66 rule outcome; per-call cost is asserted in test_grant.py and test_policy.py budget tests
    def test_without_people_manage_nothing_can_be_granted(self):
        w = self.w
        editor = User.objects.create_user("editor")
        Grant.objects.grant(editor, action="roster.edit", team=w.x, by=SYSTEM)
        self.denied(editor, action="roster.edit", team=w.x)

    # query-assertion-exempt: R66 rule outcome; per-call cost is asserted in test_grant.py and test_policy.py budget tests
    def test_anonymous_style_grantor_refused(self):
        from access.policy import check_grant

        from core.authz import ANONYMOUS

        with pytest.raises(DelegationError):
            check_grant(ANONYMOUS, self.target.pk, Grant(preset="SYSTEM_ADMIN"))

    # query-assertion-exempt: R66 rule outcome; per-call cost is asserted in test_grant.py and test_policy.py budget tests
    def test_system_use_is_unchecked_and_its_audit_has_no_actor(self):
        grant, _ = Grant.objects.grant(self.target, preset="SYSTEM_ADMIN", by=SYSTEM)
        assert grant.pk and grant.created_by is None
        assert RoleAudit.objects.get(change="grant", subject=self.target).actor is None

    # query-assertion-exempt: refusal raises before any query
    def test_a_missing_or_empty_grantor_is_a_type_error_not_a_bypass(self):
        with pytest.raises(TypeError):
            Grant.objects.grant(self.target, preset="SYSTEM_ADMIN")
        with pytest.raises(TypeError, match="SYSTEM"):
            Grant.objects.grant(self.target, preset="SYSTEM_ADMIN", by=None)
        grant, _ = Grant.objects.grant(self.target, preset="SYSTEM_ADMIN", by=SYSTEM)
        with pytest.raises(TypeError):
            Grant.objects.revoke(grant)
        with pytest.raises(TypeError):
            Grant.objects.revoke(grant, by=None)
        assert Grant.objects.filter(pk=grant.pk).exists()

    # query-assertion-exempt: R66 rule outcome; per-call cost is asserted in test_grant.py and test_policy.py budget tests
    def test_a_retried_grant_returns_the_existing_row_after_the_grantor_lost_standing(
        self,
    ):
        w = self.w
        first, created = Grant.objects.grant(
            self.target, preset="LEAGUE_ADMIN", league=w.a, by=self.sa
        )
        assert created
        for g in list(Grant.objects.filter(user=self.sa)):
            Grant.objects.revoke(g, by=SYSTEM)
        again, created = Grant.objects.grant(
            self.target, preset="LEAGUE_ADMIN", league=w.a, by=self.sa
        )
        assert (again, created) == (first, False)
        with pytest.raises(DelegationError):  # a new grant still needs standing
            Grant.objects.grant(
                self.target, preset="LEAGUE_ADMIN", league=w.b, by=self.sa
            )

    # --- revoking ---------------------------------------------------------
    # query-assertion-exempt: R66 rule outcome; per-call cost is asserted in test_grant.py and test_policy.py budget tests
    def test_last_people_manage_holder_of_a_league_cannot_be_removed(self):
        w = self.w
        sole = Grant.objects.get(user=self.la)
        with pytest.raises(DelegationError):
            Grant.objects.revoke(sole, by=self.sa)
        with pytest.raises(DelegationError):
            Grant.objects.revoke(sole, by=self.la)
        assert Grant.objects.filter(pk=sole.pk).exists()
        # a second holder (here: a single people.manage action) frees it
        Grant.objects.grant(self.target, action="people.manage", league=w.a, by=SYSTEM)
        Grant.objects.revoke(sole, by=self.sa)
        assert not Grant.objects.filter(pk=sole.pk).exists()

    # query-assertion-exempt: R66 rule outcome; per-call cost is asserted in test_grant.py and test_policy.py budget tests
    def test_inactive_holder_does_not_count(self):
        w = self.w
        ghost = User.objects.create_user("ghost", is_active=False)
        Grant.objects.grant(ghost, preset="LEAGUE_ADMIN", league=w.a, by=SYSTEM)
        with pytest.raises(DelegationError):
            Grant.objects.revoke(Grant.objects.get(user=self.la), by=self.sa)

    # query-assertion-exempt: R66 rule outcome; per-call cost is asserted in test_grant.py and test_policy.py budget tests
    def test_revoke_needs_people_manage_in_the_scope(self):
        w = self.w
        grant, _ = Grant.objects.grant(
            self.target, preset="SCOREKEEPER", team=w.y, by=SYSTEM
        )
        with pytest.raises(DelegationError):
            Grant.objects.revoke(grant, by=self.tm)  # TM of X, not Y
        Grant.objects.revoke(grant, by=self.la)  # LA of Y's league
        assert not Grant.objects.filter(pk=grant.pk).exists()

    # query-assertion-exempt: R66 rule outcome; per-call cost is asserted in test_grant.py and test_policy.py budget tests
    def test_revoking_a_team_grant_does_not_hit_the_last_holder_rule(self):
        w = self.w
        grant, _ = Grant.objects.grant(
            self.target, preset="TEAM_MANAGER", team=w.x, by=SYSTEM
        )
        Grant.objects.revoke(grant, by=self.tm)  # a TM steps a co-TM down
        assert not Grant.objects.filter(pk=grant.pk).exists()

    # query-assertion-exempt: R66 rule outcome; per-call cost is asserted in test_grant.py and test_policy.py budget tests
    def test_revoke_by_system_is_unchecked(self):
        grant = Grant.objects.get(user=self.la)
        Grant.objects.revoke(grant, by=SYSTEM)
        assert not Grant.objects.filter(pk=grant.pk).exists()

    # query-assertion-exempt: R66 rule outcome
    def test_removing_a_league_admin_needs_the_same_standing_as_appointing_one(self):
        w = self.w
        manager = User.objects.create_user("pm")
        Grant.objects.grant(manager, action="people.manage", league=w.a, by=SYSTEM)
        second, _ = Grant.objects.grant(
            self.target, preset="LEAGUE_ADMIN", league=w.a, by=SYSTEM
        )
        with pytest.raises(DelegationError):
            Grant.objects.revoke(second, by=manager)  # could never have granted it
        Grant.objects.revoke(second, by=self.la)
