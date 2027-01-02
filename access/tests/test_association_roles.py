"""Association roles page: new presets, area off/shadow/on, audited UI (#3557)."""

import pytest
from django.contrib.auth.models import User
from django.test import override_settings
from django.urls import reverse

from access.models import SYSTEM, Grant, RoleAudit
from access.service import role_admin, roles
from access.service.rollout import set_rollout
from access.tests.world import World
from core.authz import Actor
from gamedays.models import Association
from django.test import TestCase


@override_settings(AUTHZ_CONTEXT=True)
class AssociationRolesPageTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()
        cls.admin = User.objects.create_user("assoc-admin")
        Grant.objects.grant(
            cls.admin,
            preset="ASSOCIATION_ADMIN",
            association=cls.w.association,
            by=SYSTEM,
        )
        cls.target = User.objects.create_user("assoc-target")
        cls.shared = User.objects.create_user(cls.w.association.abbr)

    def setUp(self):
        set_rollout(league=self.w.a, area="people", mode="on")

    def url(self, association=None):
        return reverse(
            "access-roles-association",
            kwargs={"pk": (association or self.w.association).pk},
        )

    def area(self, mode):
        set_rollout(league="platform", area="associations", mode=mode)

    # query-assertion-exempt: page rule outcome; the standard page budget is pinned in test_roles
    def test_page_opens_while_area_is_off_and_keeps_flagfun_preset(self):
        self.client.force_login(self.admin)
        page = self.client.get(self.url())
        assert page.status_code == 200
        presets = [o.key for o in page.context["presets"]]
        assert presets == ["ASSOCIATION_MANAGER"]
        actions = [o.key for o in page.context["single_actions"]]
        assert "association.manage" not in actions
        assert "people.manage" in actions
        assert "officials.read_unmasked" in actions

    # query-assertion-exempt: R66 rule outcome; the kernel audit is covered in test_association_delegation
    def test_association_admin_grants_and_revokes_flagfun_manager_while_off(self):
        self.client.force_login(self.admin)
        response = self.client.post(
            self.url(), {"user": "assoc-target", "role": "ASSOCIATION_MANAGER"}
        )
        assert response.status_code == 303
        grant = Grant.objects.get(
            user=self.target,
            preset="ASSOCIATION_MANAGER",
            association=self.w.association,
        )
        assert RoleAudit.objects.filter(
            subject=self.target, change=RoleAudit.GRANT, actor=self.admin
        ).exists()
        response = self.client.post(self.url(), {"revoke": grant.pk})
        assert response.status_code == 303
        assert not Grant.objects.filter(pk=grant.pk).exists()
        assert RoleAudit.objects.filter(
            subject=self.target, change=RoleAudit.REVOKE, actor=self.admin
        ).exists()

    # query-assertion-exempt: rollout rule outcome; the new presets are hidden until on
    def test_new_presets_are_hidden_and_refused_off_and_shadow(self):
        from access.service.rollout import set_rollout as set_mode

        for mode in ("off", "shadow"):
            set_mode(league="platform", area="associations", mode=mode)
            self.client.force_login(self.admin)
            page = self.client.get(self.url())
            assert [o.key for o in page.context["presets"]] == ["ASSOCIATION_MANAGER"]
            response = self.client.post(
                self.url(), {"user": "assoc-target", "role": "ASSOCIATION_ADMIN"}
            )
            assert response.status_code == 303
            assert not Grant.objects.filter(
                user=self.target, preset="ASSOCIATION_ADMIN"
            ).exists()
            assert "ASSOCIATION_OFFICIALS" not in [
                o.key for o in page.context["presets"]
            ]

    # query-assertion-exempt: rollout and R66 rule outcomes; UI audit rows below
    def test_new_presets_and_association_manage_on_when_area_on(self):
        self.area("on")
        self.client.force_login(self.admin)
        page = self.client.get(self.url())
        presets = [o.key for o in page.context["presets"]]
        assert presets == [
            "ASSOCIATION_MANAGER",
            "ASSOCIATION_ADMIN",
            "ASSOCIATION_OFFICIALS",
        ]
        actions = [o.key for o in page.context["single_actions"]]
        assert "association.manage" in actions
        assert "people.manage" in actions
        options = [
            o.key
            for o in role_admin.scope_role_options(
                Actor(user=self.admin),
                f"association:{self.w.association.pk}",
            )
        ]
        assert "ASSOCIATION_ADMIN" in options
        assert "ASSOCIATION_OFFICIALS" in options
        assert "ASSOCIATION_MANAGER" in options
        assert "association.manage" in options

    # query-assertion-exempt: R66 rule outcome; the grant/revoke audit is checked in the next test
    def test_ui_grant_and_revoke_of_new_preset_are_audited(self):
        self.area("on")
        self.client.force_login(self.admin)
        response = self.client.post(
            self.url(), {"user": "assoc-target", "role": "ASSOCIATION_ADMIN"}
        )
        assert response.status_code == 303
        grant = Grant.objects.get(
            user=self.target,
            preset="ASSOCIATION_ADMIN",
            association=self.w.association,
        )
        grant_audit = RoleAudit.objects.get(
            subject=self.target,
            change=RoleAudit.GRANT,
            preset_or_action="ASSOCIATION_ADMIN",
        )
        assert grant_audit.actor == self.admin
        assert grant_audit.scope_key == f"association:{self.w.association.pk}"
        response = self.client.post(self.url(), {"revoke": grant.pk})
        assert response.status_code == 303
        assert not Grant.objects.filter(pk=grant.pk).exists()
        revoke_audit = RoleAudit.objects.get(
            subject=self.target,
            change=RoleAudit.REVOKE,
            preset_or_action="ASSOCIATION_ADMIN",
        )
        assert revoke_audit.actor == self.admin

    # query-assertion-exempt: D42 rule outcome; the shared-account check is asserted in test_roles
    def test_shared_association_account_is_refused_association_admin(self):
        self.area("on")
        self.client.force_login(self.admin)
        with pytest.raises(roles.RoleError):
            roles.grant(
                Actor(user=self.admin),
                self.w.association,
                self.shared.username,
                "ASSOCIATION_ADMIN",
            )
        assert not Grant.objects.filter(
            user=self.shared, preset="ASSOCIATION_ADMIN"
        ).exists()
