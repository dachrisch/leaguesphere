"""Association RBAC scope, Flag & Fun actions/preset, delegation and role pages (#3134)."""

from types import SimpleNamespace

import pytest
from django.contrib.auth.models import User
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.urls import reverse

from access import actions as catalogue
from access.models import SYSTEM, Grant, RoleAudit
from access.policy import DelegationError, can, scopes_for
from access.service import invitations, role_admin, roles
from access.service.rollout import set_rollout
from access.tests.world import World
from core.authz import Actor, Scopes


class AssociationGrantShapeTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()
        cls.user = User.objects.create_user("assoc-target")
        cls.boss = User.objects.create_user("assoc-boss")
        Grant.objects.grant(cls.boss, preset="SYSTEM_ADMIN", by=SYSTEM)

    # query-assertion-exempt: R66 rule outcome; the write cost is asserted in test_grant.py
    def test_association_manager_grant_derives_keys_and_audits(self):
        with self.assertNumQueries(6):
            grant, created = Grant.objects.grant(
                self.user,
                preset="ASSOCIATION_MANAGER",
                association=self.w.association,
                by=self.boss,
            )
        assert created
        assert grant.scope_key == f"association:{self.w.association.pk}"
        assert grant.grant_key == "preset:ASSOCIATION_MANAGER"
        audit = RoleAudit.objects.filter(subject=self.user).get()
        assert (audit.change, audit.preset_or_action, audit.scope_key) == (
            RoleAudit.GRANT,
            "ASSOCIATION_MANAGER",
            f"association:{self.w.association.pk}",
        )

    # query-assertion-exempt: rule outcomes only
    def test_association_action_grant_and_invalid_shapes_refused(self):
        grant, _ = Grant.objects.grant(
            self.user,
            action="flagfun.manage",
            association=self.w.association,
            by=SYSTEM,
        )
        assert grant.scope_key == f"association:{self.w.association.pk}"
        bad = (
            dict(preset="ASSOCIATION_MANAGER"),
            dict(preset="ASSOCIATION_MANAGER", league=self.w.a),
            dict(preset="ASSOCIATION_MANAGER", team=self.w.x),
            dict(preset="ASSOCIATION_MANAGER", club=self.w.club_a),
            dict(
                preset="ASSOCIATION_MANAGER",
                association=self.w.association,
                league=self.w.a,
            ),
            dict(preset="TEAM_MANAGER", association=self.w.association),
            dict(
                preset="LEAGUE_ADMIN",
                association=self.w.association,
                league=self.w.a,
            ),
            dict(action="flagfun.manage"),
            dict(action="flagfun.manage", league=self.w.a),
            dict(action="flagfun.manage", team=self.w.x),
            dict(action="flagfun.register", association=self.w.association),
            dict(action="gameday.edit", association=self.w.association),
        )
        for kw in bad:
            with self.subTest(kw=kw), pytest.raises(Exception):
                Grant.objects.grant(self.user, by=SYSTEM, **kw)
        assert Grant.objects.filter(user=self.user).count() == 1

    # query-assertion-exempt: asserts DB constraints, not a query budget
    def test_db_rejects_invalid_association_rows(self):
        base = Grant.objects.model._base_manager
        wrong = (
            dict(
                preset="ASSOCIATION_MANAGER",
                association_id=self.w.association.pk,
                scope_key=f"association:{self.w.association.pk + 99}",
                grant_key="preset:ASSOCIATION_MANAGER",
            ),
            dict(
                preset="ASSOCIATION_MANAGER",
                association_id=self.w.association.pk,
                scope_key=f"association:{self.w.association.pk}",
                grant_key="preset:LEAGUE_ADMIN",
            ),
            dict(
                preset="SYSTEM_ADMIN",
                association_id=self.w.association.pk,
                scope_key=f"association:{self.w.association.pk}",
                grant_key="preset:SYSTEM_ADMIN",
            ),
            dict(
                preset="ASSOCIATION_MANAGER",
                scope_key="association:1",
                grant_key="preset:ASSOCIATION_MANAGER",
            ),
            dict(
                action="flagfun.manage",
                association_id=self.w.association.pk,
                scope_key="sys",
                grant_key="action:flagfun.manage",
            ),
        )
        for kw in wrong:
            with (
                self.subTest(kw=kw),
                pytest.raises(IntegrityError),
                transaction.atomic(),
            ):
                base.bulk_create([Grant(user=self.user, **kw)])


class AssociationPolicyTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()

    # query-assertion-exempt: decision matrix over a fixed world
    def test_association_manager_manages_own_association_and_registrations(self):
        w = self.w
        actor = w.user_with(
            "am", preset="ASSOCIATION_MANAGER", association=w.association
        )
        registration = SimpleNamespace(association_id=w.association.pk)
        other = SimpleNamespace(association_id=w.association2.pk)
        with self.assertNumQueries(1):
            assert can(actor, "flagfun.manage", w.association)
            assert can(actor, "flagfun.manage", registration)
            assert not can(actor, "flagfun.manage", w.association2)
            assert not can(actor, "flagfun.manage", other)
            assert not can(actor, "flagfun.manage", None)
        # an explicit league neither widens nor narrows an association grant
        assert can(w.fresh(actor), "flagfun.manage", w.association, league=w.a)
        assert can(w.fresh(actor), "flagfun.manage", w.association, league=w.b)
        assert not can(w.fresh(actor), "flagfun.register", w.x)
        assert not can(w.fresh(actor), "people.manage", w.association)
        stranger = Actor(user=User.objects.create_user("plain-assoc"))
        assert not can(stranger, "flagfun.manage", w.association)
        sa = w.user_with("sa-assoc", preset="SYSTEM_ADMIN")
        assert can(w.fresh(sa), "flagfun.manage", w.association)
        assert can(w.fresh(sa), "flagfun.manage", registration)

    # query-assertion-exempt: decision matrix over a fixed world
    def test_team_manager_and_team_account_register_own_team_only(self):
        w = self.w
        for preset in ("TEAM_MANAGER", "TEAM_ACCOUNT"):
            actor = w.user_with(f"reg-{preset}", preset=preset, team=w.x)
            with self.assertNumQueries(1):
                assert can(actor, "flagfun.register", w.x)
                assert not can(actor, "flagfun.register", w.y)
            assert not can(w.fresh(actor), "flagfun.manage", w.association)
        la = w.user_with("la-reg", preset="LEAGUE_ADMIN", league=w.a)
        assert not can(la, "flagfun.register", w.x)
        assert not can(w.fresh(la), "flagfun.manage", w.association)

    # query-assertion-exempt: decision matrix over a fixed world
    def test_scopes_for_includes_association(self):
        w = self.w
        actor = w.user_with(
            "am-scopes", preset="ASSOCIATION_MANAGER", association=w.association
        )
        with self.assertNumQueries(1):
            got = scopes_for(actor, "flagfun.manage")
        assert got == Scopes(
            False,
            frozenset(),
            frozenset(),
            frozenset(),
            frozenset({w.association.pk}),
        )
        assert got.association_ids == frozenset({w.association.pk})
        team = w.user_with("tm-scopes", preset="TEAM_MANAGER", team=w.x)
        with self.assertNumQueries(1):
            assert scopes_for(team, "flagfun.register").team_ids == frozenset({w.x.pk})
        assert scopes_for(actor, "flagfun.register") == Scopes()


class AssociationDelegationTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()
        cls.sa = User.objects.create_user("sa")
        Grant.objects.grant(cls.sa, preset="SYSTEM_ADMIN", by=SYSTEM)
        cls.target = User.objects.create_user("target")
        cls.manager = User.objects.create_user("manager")
        Grant.objects.grant(
            cls.manager,
            preset="ASSOCIATION_MANAGER",
            association=cls.w.association,
            by=SYSTEM,
        )

    # query-assertion-exempt: R66 rule outcomes
    def test_plain_association_manager_cannot_grant_or_revoke_association_manager(self):
        w = self.w
        grant, created = Grant.objects.grant(
            self.target,
            preset="ASSOCIATION_MANAGER",
            association=w.association,
            by=self.sa,
        )
        assert created and grant.association_id == w.association.pk
        with pytest.raises(DelegationError):
            Grant.objects.grant(
                self.target,
                preset="ASSOCIATION_MANAGER",
                association=w.association2,
                by=self.manager,
            )
        with pytest.raises(DelegationError):
            Grant.objects.grant(
                User.objects.create_user("self-manager"),
                preset="ASSOCIATION_MANAGER",
                association=w.association,
                by=self.manager,
            )
        with pytest.raises(DelegationError):
            Grant.objects.revoke(grant, by=self.manager)
        Grant.objects.revoke(grant, by=self.sa)
        assert not Grant.objects.filter(pk=grant.pk).exists()

    # query-assertion-exempt: R66 rule outcomes
    def test_association_people_manager_grants_actions_and_association_presets(self):
        w = self.w
        pm = User.objects.create_user("assoc-pm")
        Grant.objects.grant(
            pm, action="people.manage", association=w.association, by=SYSTEM
        )
        Grant.objects.grant(
            pm, action="flagfun.manage", association=w.association, by=SYSTEM
        )
        action_grant, created = Grant.objects.grant(
            self.target,
            action="flagfun.manage",
            association=w.association,
            by=pm,
        )
        assert created and action_grant.association_id == w.association.pk
        preset_grant, created = Grant.objects.grant(
            self.target,
            preset="ASSOCIATION_MANAGER",
            association=w.association,
            by=pm,
        )
        assert created and preset_grant.association_id == w.association.pk
        admin_grant, created = Grant.objects.grant(
            self.target,
            preset="ASSOCIATION_ADMIN",
            association=w.association,
            by=pm,
        )
        assert created and admin_grant.association_id == w.association.pk
        Grant.objects.revoke(action_grant, by=pm)
        assert not Grant.objects.filter(pk=action_grant.pk).exists()
        with pytest.raises(DelegationError):
            Grant.objects.grant(
                self.target,
                action="flagfun.manage",
                association=w.association2,
                by=pm,
            )
        with pytest.raises(DelegationError):
            Grant.objects.grant(
                self.target,
                preset="ASSOCIATION_MANAGER",
                association=w.association2,
                by=pm,
            )

    # query-assertion-exempt: rule outcomes only
    def test_association_people_manager_and_system_admin_revoke_association_manager(
        self,
    ):
        w = self.w
        pm = User.objects.create_user("assoc-revoke-pm")
        Grant.objects.grant(
            pm, action="people.manage", association=w.association, by=SYSTEM
        )
        grant, _ = Grant.objects.grant(
            self.target,
            preset="ASSOCIATION_MANAGER",
            association=w.association,
            by=SYSTEM,
        )
        rows = {row.pk: row for row in roles.grants_in(Actor(user=pm), w.association)}
        assert rows[grant.pk].revocable
        roles.revoke(Actor(user=pm), w.association, grant.pk)
        assert not Grant.objects.filter(pk=grant.pk).exists()
        second, _ = Grant.objects.grant(
            self.target,
            preset="ASSOCIATION_MANAGER",
            association=w.association,
            by=SYSTEM,
        )
        rows = roles.grants_of(Actor(user=self.sa), self.target)
        assert any(
            row.scope_kind == "association" and row.scope_id == w.association.pk
            for row in rows
        )
        assert roles.options(Actor(user=pm), w.association2) == ([], [])
        assert role_admin.search_associations(Actor(user=pm), " ") == []
        assert [
            a.pk for a in role_admin.search_associations(Actor(user=pm), "World")
        ] == [w.association.pk]
        no_assoc_pm = Actor(user=User.objects.create_user("no-assoc-pm"))
        assert role_admin.search_associations(no_assoc_pm, "World") == []
        with pytest.raises(roles.RoleError):
            invitations.pending_in(w.association)
        roles.revoke(Actor(user=self.sa), w.association, second.pk)
        assert not Grant.objects.filter(pk=second.pk).exists()
        action_grant, _ = Grant.objects.grant(
            self.target,
            action="flagfun.manage",
            association=w.association,
            by=SYSTEM,
        )
        roles.revoke_grant(Actor(user=self.sa), action_grant.pk)
        assert not Grant.objects.filter(pk=action_grant.pk).exists()

    # query-assertion-exempt: rule outcomes only
    def test_association_people_manager_can_search_people_in_its_association(self):
        w = self.w
        pm = User.objects.create_user("assoc-search-pm")
        Grant.objects.grant(
            pm, action="people.manage", association=w.association, by=SYSTEM
        )
        Grant.objects.grant(
            self.target,
            preset="ASSOCIATION_MANAGER",
            association=w.association,
            by=SYSTEM,
        )
        found = role_admin.search_people(Actor(user=pm), "target")
        assert [user.pk for user in found] == [self.target.pk]

    # query-assertion-exempt: R66 rule outcomes
    def test_last_people_manage_holder_of_an_association_cannot_be_removed(self):
        w = self.w
        sole = Grant.objects.grant(
            self.manager,
            action="people.manage",
            association=w.association,
            by=SYSTEM,
        )[0]
        with pytest.raises(DelegationError):
            Grant.objects.revoke(sole, by=self.sa)
        assert Grant.objects.filter(pk=sole.pk).exists()
        Grant.objects.grant(
            self.target,
            action="people.manage",
            association=w.association,
            by=SYSTEM,
        )
        Grant.objects.revoke(sole, by=self.sa)
        assert not Grant.objects.filter(pk=sole.pk).exists()


@override_settings(AUTHZ_CONTEXT=True)
class AssociationRolesPageTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()
        cls.sa = User.objects.create_user("sa", email="sa@example.org")
        Grant.objects.grant(cls.sa, preset="SYSTEM_ADMIN", by=SYSTEM)
        cls.target = User.objects.create_user("target", email="target@example.org")
        cls.la = User.objects.create_user("la")
        Grant.objects.grant(cls.la, preset="LEAGUE_ADMIN", league=cls.w.a, by=SYSTEM)
        cls.manager = User.objects.create_user("assoc-manager")
        Grant.objects.grant(
            cls.manager,
            preset="ASSOCIATION_MANAGER",
            association=cls.w.association,
            by=SYSTEM,
        )

    def setUp(self):
        set_rollout(league=self.w.a, area="people", mode="on")

    def url(self, association=None):
        return reverse(
            "access-roles-association",
            kwargs={"pk": (association or self.w.association).pk},
        )

    # query-assertion-exempt: rule and page outcome; the POST is audited below
    def test_system_admin_grants_and_revokes_association_manager(self):
        self.client.force_login(self.sa)
        page = self.client.get(self.url())
        assert page.status_code == 200
        assert [o.key for o in page.context["presets"]] == ["ASSOCIATION_MANAGER"]
        body = page.content.decode()
        assert self.w.association.name in body
        assert 'id="invite-form"' not in body
        response = self.client.post(
            self.url(), {"user": "target", "role": "ASSOCIATION_MANAGER"}
        )
        assert response.status_code == 303
        grant = Grant.objects.get(user=self.target)
        assert (grant.preset, grant.association_id) == (
            "ASSOCIATION_MANAGER",
            self.w.association.pk,
        )
        assert RoleAudit.objects.filter(
            subject=self.target, change=RoleAudit.GRANT, actor=self.sa
        ).exists()
        self.client.force_login(self.sa)
        response = self.client.get(self.url())
        row = next(r for r in response.context["grants"] if r.username == "target")
        assert row.revocable and row.scope_kind == "association"
        response = self.client.post(self.url(), {"revoke": grant.pk})
        assert response.status_code == 303
        assert not Grant.objects.filter(pk=grant.pk).exists()
        assert RoleAudit.objects.filter(
            subject=self.target, change=RoleAudit.REVOKE, actor=self.sa
        ).exists()

    # query-assertion-exempt: rule outcome
    def test_non_authorized_users_are_denied(self):
        url = self.url()
        assert self.client.get(url).status_code == 302
        for user in (self.target, self.la, self.manager):
            self.client.force_login(user)
            assert self.client.get(url).status_code == 403
        self.client.force_login(self.sa)
        assert self.client.get(self.url(self.w.association2)).status_code == 200

    # query-assertion-exempt: link markup only
    def test_people_index_and_user_catalog_navigate_to_associations(self):
        self.client.force_login(self.sa)
        index = self.client.get(reverse("access-people"))
        assert index.status_code == 200
        assert self.url() in index.content.decode()
        assert {a.pk for a in index.context["associations"]} == {
            self.w.association.pk,
            self.w.association2.pk,
        }
        user_page = self.client.get(
            reverse("access-roles-user", kwargs={"pk": self.target.pk})
        )
        assert user_page.status_code == 200
        catalog = {entry["key"]: entry for entry in user_page.context["grant_catalog"]}
        assert {s["key"] for s in catalog["association"]["scopes"]} == {
            f"association:{self.w.association.pk}",
            f"association:{self.w.association2.pk}",
        }
        assert role_admin.scope_by_key(f"association:{self.w.association.pk}") == (
            self.w.association
        )
        assert role_admin.scope_by_key("association:999999") is None
        found = role_admin.search_associations(Actor(user=self.sa), "World")
        assert {a.pk for a in found} == {
            self.w.association.pk,
            self.w.association2.pk,
        }

    # query-assertion-exempt: rule outcome and helper access
    def test_association_people_manager_can_open_its_page(self):
        pm = User.objects.create_user("assoc-page-pm")
        Grant.objects.grant(
            pm, action="people.manage", association=self.w.association, by=SYSTEM
        )
        self.client.force_login(pm)
        page = self.client.get(self.url())
        assert page.status_code == 200
        assert "ASSOCIATION_MANAGER" in [o.key for o in page.context["presets"]]
        assert "people.manage" in [o.key for o in page.context["single_actions"]]
        assert "flagfun.manage" not in [o.key for o in page.context["single_actions"]]
        assert roles.manages_people(Actor(user=pm))
        assert [a.pk for a in roles.managed_associations(Actor(user=pm))] == [
            self.w.association.pk
        ]
