"""Association delegation reach and the R66 preset exception (#3568)."""

import datetime

import pytest
from django.contrib.auth.models import User
from django.test import TestCase

from access import actions as catalogue
from access.models import SYSTEM, Grant, RoleAudit
from access.policy import DelegationError, check_grant, check_revoke
from access.models.grant import derive_and_validate
from access.service import role_admin, roles
from access.tests.world import World
from core.authz import Actor
from gamedays.models import (
    Association,
    Club,
    Gameday,
    Gameinfo,
    Gameresult,
    League,
    Season,
    SeasonLeagueTeam,
    Team,
)


class AssociationDelegationWorld(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.season = Season.objects.create(name="2030")
        cls.ifaf = Association.objects.create(abbr="IFAF", name="International")
        cls.afvd = Association.objects.create(
            abbr="AFVD", name="Germany", parent=cls.ifaf
        )
        cls.afvby = Association.objects.create(
            abbr="AFVBy", name="Bavaria", parent=cls.afvd
        )
        cls.grandchild = Association.objects.create(
            abbr="GC", name="Grandchild", parent=cls.afvby
        )
        cls.unrelated = Association.objects.create(
            abbr="OTHER", name="Other", parent=cls.ifaf
        )
        cls.dffl = League.objects.create(name="DFFL", association=cls.afvd)
        cls.bayern = League.objects.create(name="Bayernliga", association=cls.afvby)
        cls.foreign = League.objects.create(name="Foreign", association=cls.unrelated)
        cls.club_afvd = Club.objects.create(
            name="AFVD National", association=cls.afvd, is_representative=True
        )
        cls.club_munich = Club.objects.create(
            name="Munich Spatzen", association=cls.afvby
        )
        cls.club_other = Club.objects.create(
            name="Other Club", association=cls.unrelated
        )
        cls.team_national = Team.objects.create(
            name="AFVD National Team",
            description="AFVD National Team",
            location="x",
            club=cls.club_afvd,
        )
        cls.team_munich = Team.objects.create(
            name="Munich Spatzen",
            description="Munich Spatzen",
            location="x",
            club=cls.club_munich,
        )
        cls.team_other = Team.objects.create(
            name="Other Team",
            description="Other Team",
            location="x",
            club=cls.club_other,
        )
        for league, teams in (
            (cls.dffl, (cls.team_national, cls.team_munich, cls.team_other)),
            (cls.bayern, (cls.team_munich,)),
            (cls.foreign, (cls.team_other,)),
        ):
            row = SeasonLeagueTeam.objects.create(season=cls.season, league=league)
            row.teams.add(*teams)

    def actor(self, name, preset, association):
        user = User.objects.create_user(name)
        Grant.objects.grant(user, preset=preset, association=association, by=SYSTEM)
        return user

    def admin(self, name, association):
        return self.actor(name, "ASSOCIATION_ADMIN", association)

    def ok(self, grantor_user, subject, **kw):
        grant, created = Grant.objects.grant(subject, by=grantor_user, **kw)
        assert created
        return grant

    def denied(self, grantor_user, subject, **kw):
        before = Grant.objects.filter(user=subject).count()
        with pytest.raises(DelegationError):
            Grant.objects.grant(subject, by=grantor_user, **kw)
        assert Grant.objects.filter(user=subject).count() == before


class AssociationGrantReachTest(AssociationDelegationWorld):
    # query-assertion-exempt: R66 rule outcomes; flat budget in test_association_delegation_query_budget
    def test_afvd_appoints_child_admin_owned_league_and_member_of_own_org(self):
        afvd = self.admin("afvd-appointer", self.afvd)
        target = User.objects.create_user("target")
        grant = self.ok(
            afvd, target, preset="ASSOCIATION_ADMIN", association=self.afvby
        )
        assert grant.association_id == self.afvby.pk
        # own association colleague and direct child officials coordinator
        self.ok(afvd, target, preset="ASSOCIATION_ADMIN", association=self.afvd)
        self.ok(
            afvd,
            target,
            preset="ASSOCIATION_OFFICIALS",
            association=self.afvby,
        )
        # owned league, its member club and member team
        self.ok(afvd, target, preset="LEAGUE_ADMIN", league=self.dffl)
        self.ok(afvd, target, preset="CLUB_MANAGER", club=self.club_afvd)
        self.ok(afvd, target, preset="TEAM_MANAGER", team=self.team_national)
        self.ok(afvd, target, preset="SCOREKEEPER", team=self.team_national)
        # a platform preset stays out of association reach
        self.denied(afvd, target, preset="OFFICIALS_COORDINATOR")
        # association audit records the acting grantor
        audit = (
            RoleAudit.objects.filter(
                change=RoleAudit.GRANT,
                subject=target,
                preset_or_action="ASSOCIATION_ADMIN",
            )
            .order_by("-pk")
            .first()
        )
        assert audit.actor_id == afvd.pk

    # query-assertion-exempt: R66 rule outcome; flat budget pinned separately
    def test_afvd_cannot_reach_into_child_association_org(self):
        afvd = self.admin("afvd-denied", self.afvd)
        target = User.objects.create_user("target-denied")
        # AFVD cannot appoint the child's club manager or team managers
        self.denied(afvd, target, preset="CLUB_MANAGER", club=self.club_munich)
        self.denied(afvd, target, preset="TEAM_MANAGER", team=self.team_munich)
        self.denied(afvd, target, preset="SCOREKEEPER", team=self.team_munich)
        # nor the child's league, grandchild admin, or unrelated association
        self.denied(afvd, target, preset="LEAGUE_ADMIN", league=self.bayern)
        self.denied(
            afvd, target, preset="ASSOCIATION_ADMIN", association=self.grandchild
        )
        self.denied(
            afvd, target, preset="ASSOCIATION_ADMIN", association=self.unrelated
        )
        self.denied(afvd, target, preset="CLUB_MANAGER", club=self.club_other)
        self.denied(afvd, target, preset="TEAM_MANAGER", team=self.team_other)

    # query-assertion-exempt: R66 rule outcome
    def test_afvby_reaches_its_own_org_but_not_parent_or_sibling(self):
        afvby = self.admin("afvby-appointer", self.afvby)
        target = User.objects.create_user("target-bavaria")
        self.ok(afvby, target, preset="CLUB_MANAGER", club=self.club_munich)
        self.ok(afvby, target, preset="TEAM_MANAGER", team=self.team_munich)
        self.ok(afvby, target, preset="LEAGUE_ADMIN", league=self.bayern)
        self.ok(afvby, target, preset="ASSOCIATION_OFFICIALS", association=self.afvby)
        self.denied(afvby, target, preset="CLUB_MANAGER", club=self.club_afvd)
        self.denied(afvby, target, preset="TEAM_MANAGER", team=self.team_national)
        self.denied(afvby, target, preset="LEAGUE_ADMIN", league=self.dffl)
        self.denied(afvby, target, preset="ASSOCIATION_ADMIN", association=self.afvd)
        # a direct child association's preset is within its reach
        self.ok(afvby, target, preset="ASSOCIATION_ADMIN", association=self.grandchild)

    # query-assertion-exempt: R66 rule outcomes
    def test_grandparent_and_unrelated_admins_are_refused(self):
        ifaf = self.admin("ifaf-appointer", self.ifaf)
        unrelated = self.admin("unrelated-admin", self.unrelated)
        target = User.objects.create_user("target-other")
        other = User.objects.create_user("target-unrelated")
        # IFAF appoints its direct child AFVD, but not the grandchild AFVBy
        self.ok(ifaf, target, preset="ASSOCIATION_ADMIN", association=self.afvd)
        self.denied(ifaf, target, preset="ASSOCIATION_ADMIN", association=self.afvby)
        self.denied(
            ifaf, target, preset="ASSOCIATION_ADMIN", association=self.grandchild
        )
        self.denied(unrelated, other, preset="ASSOCIATION_ADMIN", association=self.afvd)
        self.denied(unrelated, other, preset="CLUB_MANAGER", club=self.club_munich)

    # query-assertion-exempt: R66 rule outcome; strict R66 pinned as the contrast
    def test_league_grantor_keeps_strict_r66_without_club_manage(self):
        league_pm = User.objects.create_user("league-pm")
        for action in catalogue.PRESETS["CLUB_MANAGER"].actions - {"club.manage"}:
            Grant.objects.grant(league_pm, action=action, league=self.dffl, by=SYSTEM)
        target = User.objects.create_user("target-club")
        # They hold every CLUB_MANAGER action except club.manage; the
        # association preset exception does not apply to a league grantor.
        self.denied(league_pm, target, preset="CLUB_MANAGER", club=self.club_munich)
        # They do hold the team manager actions, so that preset still passes.
        self.ok(league_pm, target, preset="TEAM_MANAGER", team=self.team_munich)

    # query-assertion-exempt: R66 rule outcomes
    def test_team_and_club_presets_need_current_season(self):
        afvby = self.admin("afvby-season", self.afvby)
        target = User.objects.create_user("target-season")
        lonely = Team.objects.create(
            name="Lonely", description="Lonely", location="x", club=self.club_munich
        )
        self.denied(afvby, target, preset="TEAM_MANAGER", team=lonely)
        self.denied(afvby, target, preset="SCOREKEEPER", team=lonely)


class AssociationPresetDelegationTest(AssociationDelegationWorld):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.sa = User.objects.create_user("sa")
        Grant.objects.grant(cls.sa, preset="SYSTEM_ADMIN", by=SYSTEM)

    # query-assertion-exempt: R66 rule outcomes; audits asserted below
    def test_afvd_admin_grants_and_revokes_association_manager_in_reach(self):
        afvd = self.admin("afvd-am", self.afvd)
        target = User.objects.create_user("target-am")
        own = self.ok(afvd, target, preset="ASSOCIATION_MANAGER", association=self.afvd)
        child = self.ok(
            afvd, target, preset="ASSOCIATION_MANAGER", association=self.afvby
        )
        assert (
            RoleAudit.objects.filter(
                change=RoleAudit.GRANT,
                subject=target,
                preset_or_action="ASSOCIATION_MANAGER",
                actor=afvd,
            ).count()
            == 2
        )
        Grant.objects.revoke(own, by=afvd)
        Grant.objects.revoke(child, by=afvd)
        assert (
            RoleAudit.objects.filter(
                change=RoleAudit.REVOKE,
                subject=target,
                preset_or_action="ASSOCIATION_MANAGER",
                actor=afvd,
            ).count()
            == 2
        )

    # query-assertion-exempt: R66 rule outcomes
    def test_association_manager_grants_are_refused_outside_its_reach(self):
        afvd = self.admin("afvd-am-denied", self.afvd)
        ifaf = self.admin("ifaf-am-denied", self.ifaf)
        unrelated = self.admin("other-am-denied", self.unrelated)
        plain = self.actor("plain-am", "ASSOCIATION_MANAGER", self.afvd)
        target = User.objects.create_user("target-am-denied")
        for grantor, association in (
            (afvd, self.grandchild),
            (afvd, self.unrelated),
            (ifaf, self.afvby),
            (unrelated, self.afvd),
            (plain, self.afvd),
        ):
            self.denied(
                grantor,
                target,
                preset="ASSOCIATION_MANAGER",
                association=association,
            )
        # a plain association manager cannot revoke either (no people.manage)
        existing, _ = Grant.objects.grant(
            target,
            preset="ASSOCIATION_MANAGER",
            association=self.afvd,
            by=SYSTEM,
        )
        with pytest.raises(DelegationError):
            Grant.objects.revoke(existing, by=plain)
        assert Grant.objects.filter(pk=existing.pk).exists()

    # query-assertion-exempt: R66 rule outcome
    def test_system_admin_keeps_association_manager_right(self):
        target = User.objects.create_user("target-sa-am")
        grant = self.ok(
            self.sa, target, preset="ASSOCIATION_MANAGER", association=self.afvd
        )
        Grant.objects.revoke(grant, by=self.sa)
        assert not Grant.objects.filter(pk=grant.pk).exists()

    # query-assertion-exempt: R66 rule outcome
    def test_self_grant_is_refused_even_inside_the_reach(self):
        afvd = self.admin("afvd-self", self.afvd)
        for preset, association in (
            ("ASSOCIATION_ADMIN", self.afvby),
            ("ASSOCIATION_OFFICIALS", self.afvd),
            ("ASSOCIATION_MANAGER", self.afvd),
            ("ASSOCIATION_MANAGER", self.afvby),
        ):
            with pytest.raises(DelegationError):
                Grant.objects.grant(
                    afvd,
                    by=afvd,
                    preset=preset,
                    association=association,
                )

    # query-assertion-exempt: R66 rule outcome
    def test_last_association_people_manage_holder_cannot_be_removed(self):
        afvd = self.admin("afvd-last-parent", self.afvd)
        child = self.admin("afvby-last", self.afvby)
        sole = Grant.objects.get(user=child, preset="ASSOCIATION_ADMIN")
        with pytest.raises(DelegationError):
            Grant.objects.revoke(sole, by=afvd)
        assert Grant.objects.filter(pk=sole.pk).exists()
        # a second holder in the child association frees revocation
        colleague = User.objects.create_user("afvby-colleague")
        Grant.objects.grant(
            colleague,
            preset="ASSOCIATION_ADMIN",
            association=self.afvby,
            by=SYSTEM,
        )
        Grant.objects.revoke(sole, by=afvd)
        assert not Grant.objects.filter(pk=sole.pk).exists()
        # the system admin cannot remove the last holder either
        last = Grant.objects.get(user=colleague, preset="ASSOCIATION_ADMIN")
        with pytest.raises(DelegationError):
            Grant.objects.revoke(last, by=self.sa)

    # query-assertion-exempt: R66 rule outcome
    def test_roles_page_matching_revoke_rule(self):
        afvd = self.admin("afvd-roles", self.afvd)
        target = User.objects.create_user("target-roles-am")
        grant = self.ok(
            afvd, target, preset="ASSOCIATION_MANAGER", association=self.afvby
        )
        other = User.objects.create_user("other-roles")
        unrelated = self.admin("unrelated-roles", self.unrelated)
        other_grant, _ = Grant.objects.grant(
            other,
            preset="ASSOCIATION_MANAGER",
            association=self.afvd,
            by=SYSTEM,
        )
        assert roles.may_grant(
            Actor(user=afvd),
            None,
            None,
            preset="ASSOCIATION_MANAGER",
            association=self.afvby,
        )
        assert roles.may_grant(
            Actor(user=afvd),
            None,
            None,
            preset="ASSOCIATION_ADMIN",
            association=self.afvby,
        )
        rows = {r.pk: r for r in roles.grants_in(Actor(user=afvd), self.afvby)}
        assert rows[grant.pk].revocable
        outsider = Actor(user=User.objects.create_user("outsider-roles"))
        outsider_rows = {r.pk: r for r in roles.grants_in(outsider, self.afvd)}
        assert not outsider_rows[other_grant.pk].revocable
        assert not roles.may_grant(
            Actor(user=unrelated),
            None,
            None,
            preset="ASSOCIATION_MANAGER",
            association=self.afvby,
        )

    # query-assertion-exempt: helper outcomes and cache; budget asserted below
    def test_roles_reach_helpers_cover_association_members_and_empty(self):
        afvd_user = self.admin("afvd-helpers", self.afvd)
        no_assoc = Actor(user=User.objects.create_user("no-assoc-reach"))
        with self.assertNumQueries(1):
            assert not roles.reaches_club(no_assoc, self.club_afvd.pk)
        actor = Actor(user=afvd_user)
        with self.assertNumQueries(2):
            assert roles.reaches_club(actor, self.club_afvd.pk)
            assert roles.reaches_club(actor, self.club_afvd.pk)
            assert not roles.reaches_club(actor, self.club_munich.pk)


class AssociationRevokeGuardTest(AssociationDelegationWorld):
    # query-assertion-exempt: R66 rule outcomes
    def test_anonymous_and_out_of_scope_revokes_are_refused(self):
        target = User.objects.create_user("target-revoke-guard")
        grant, _ = Grant.objects.grant(
            target,
            preset="ASSOCIATION_MANAGER",
            association=self.afvd,
            by=SYSTEM,
        )
        with pytest.raises(DelegationError, match="people.manage is required"):
            check_revoke(Actor(), grant)
        league_admin = User.objects.create_user("league-admin-revoke-guard")
        Grant.objects.grant(
            league_admin, preset="LEAGUE_ADMIN", league=self.dffl, by=SYSTEM
        )
        with pytest.raises(
            DelegationError, match="association people manager in reach"
        ):
            check_revoke(Actor(user=league_admin), grant)


class AssociationDelegationQueryBudgetTest(AssociationDelegationWorld):
    def test_query_budget_is_flat_for_many_checks(self):
        afvd = self.admin("afvd-budget", self.afvd)
        actor = Actor(user=afvd)
        target_id = User.objects.create_user("target-budget").pk
        child = User.objects.create_user("child-budget").pk
        # five preset checks against data already loaded once for this actor
        checks = [
            (target_id, "ASSOCIATION_ADMIN", {"association": self.afvby}),
            (target_id, "ASSOCIATION_OFFICIALS", {"association": self.afvby}),
            (target_id, "ASSOCIATION_MANAGER", {"association": self.afvby}),
            (child, "LEAGUE_ADMIN", {"preset": None, "league": self.dffl}),
            (child, "CLUB_MANAGER", {"preset": None, "club": self.club_afvd}),
        ]
        with self.assertNumQueries(4):
            # grants, the direct child parent row, owned leagues, member clubs
            for subject, preset, kwargs in checks:
                row = Grant(
                    user_id=subject,
                    preset=preset,
                    league=kwargs.get("league"),
                    club=kwargs.get("club"),
                    association=kwargs.get("association"),
                )
                derive_and_validate(row)
                check_grant(actor, subject, row)
