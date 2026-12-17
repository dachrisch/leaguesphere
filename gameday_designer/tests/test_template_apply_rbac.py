"""Applying a template and the designer config through the kernel (R6-8, D59).

Applying a template is two writes (C-87): the template's own write right
(owner, else the sharing level's action: ``template.share`` for association and
private, ``template.share_global`` for global) AND ``gameday.edit`` on the
gameday named by ``gameday_id``. With the areas *off* the legacy rule is
today's: staff only, whatever the template or gameday ownership.

The designer config's ``permissions`` map is a coarse hint (C-89):
``template.share`` says the actor holds it in *some* league, while the
per-template gate above stays the authority.

Roles: X is in league A and association P; Z is in league B (no association).
"""

import datetime
from http import HTTPStatus

from django.contrib.auth.models import User
from django.test import TestCase
from rest_framework.test import APIClient

from access.models import AuditEvent
from access.service.rollout import set_rollout
from access.tests.world import World
from core.authz import ON
from gameday_designer.models import ScheduleTemplate, TemplateSlot
from gamedays.models import Association, Gameday, Team
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches

PRIVATE = ScheduleTemplate.SHARING_PRIVATE
ASSOCIATION = ScheduleTemplate.SHARING_ASSOCIATION
GLOBAL = ScheduleTemplate.SHARING_GLOBAL

MISSING = object()


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = w = World()
        cls.assoc = Association.objects.create(abbr="P", name="P")
        Team.objects.filter(pk=w.x.pk).update(association=cls.assoc)  # X is in P
        grant = lambda name, **g: w.user_with(name, **g).user
        cls.la = grant("la", preset="LEAGUE_ADMIN", league=w.a)
        cls.la_b = grant("la_b", preset="LEAGUE_ADMIN", league=w.b)
        cls.sa = grant("sa", preset="SYSTEM_ADMIN")
        cls.tm = grant("tm", preset="TEAM_MANAGER", team=w.x)
        cls.staff = User.objects.create_user("staff", is_staff=True)
        cls.owner = User.objects.create_user("owner")
        cls.own_gd = Gameday.objects.create(
            name="own",
            season=w.season,
            league=w.a,
            date=w.date,
            start=datetime.time(10),
            author=cls.owner,
            status=Gameday.STATUS_PUBLISHED,
        )
        cls.private_a = cls.template(
            "private_a", PRIVATE, created_by=cls.owner, league=w.a
        )
        cls.assoc_b = cls.template(
            "assoc_b",
            ASSOCIATION,
            created_by=cls.owner,
            league=w.b,
            association=cls.assoc,
        )
        cls.global_a = cls.template(
            "global_a", GLOBAL, created_by=cls.owner, league=w.a
        )
        cls.private_b = cls.template(
            "private_b", PRIVATE, created_by=cls.la_b, league=w.b
        )

    @classmethod
    def template(cls, name, sharing, **kw):
        template = ScheduleTemplate.objects.create(
            name=name, num_teams=4, num_fields=1, sharing=sharing, **kw
        )
        TemplateSlot.objects.create(
            template=template,
            field=1,
            slot_order=1,
            stage="Vorrunde",
            standing="Gruppe 1",
            home_group=0,
            home_team=0,
            away_group=0,
            away_team=1,
        )
        return template

    def setUp(self):
        pin_request_path_caches()

    def on(self, mode=ON):
        for area in ("templates", "misc", "gamedays"):
            set_rollout(league="all", area=area, mode=mode)
        pin_request_path_caches()

    def api(self, user):
        client = APIClient()
        client.force_authenticate(user)
        return client

    def apply(self, user, template, gameday=MISSING):
        data = {"team_mapping": {"0_0": self.w.x.pk, "0_1": self.w.y.pk}}
        if gameday is not MISSING:
            data["gameday_id"] = gameday if isinstance(gameday, int) else gameday.pk
        # the association filter makes an association template visible to a
        # non-staff user (the library's own rule, R3-8/R5-3)
        query = (
            f"?association={template.association_id}" if template.association_id else ""
        )
        return self.api(user).post(
            f"/api/designer/templates/{template.pk}/apply/{query}",
            data,
            format="json",
        )

    def config(self, user):
        return self.api(user).get("/api/designer/config/")


class TestApplyOff(Base):
    """No area on: the apply route keeps today's staff-only rule."""

    def test_off_only_staff_applies(self):
        with self.assertNumQueries(3):
            response = self.apply(self.la, self.assoc_b, self.w.gd)
        assert response.status_code == HTTPStatus.FORBIDDEN
        # not even the template's owner or a system admin without staff
        assert self.apply(self.owner, self.private_a, self.own_gd).status_code == 403
        assert self.apply(self.sa, self.global_a, self.w.gd).status_code == 403
        # staff passes regardless of template and gameday ownership
        assert self.apply(self.staff, self.assoc_b, self.w.gd_b).status_code == 200


class TestApplyOn(Base):
    """Every area on: both writes through the kernel."""

    def test_on_the_owner_needs_gameday_edit_too(self):
        self.on()
        with self.assertNumQueries(6):
            response = self.apply(self.owner, self.private_a, self.w.gd)
        assert response.status_code == HTTPStatus.FORBIDDEN
        # the same template onto the gameday the owner authored
        assert self.apply(self.owner, self.private_a, self.own_gd).status_code == 200

    def test_on_a_league_admin_applies_inside_their_league(self):
        self.on()
        # 40 = 39 + the cascade delete of the push outbox rows of the games
        # this apply deletes and re-creates (F2.2).
        with self.assertNumQueries(40):
            response = self.apply(self.la, self.assoc_b, self.w.gd)
        assert response.status_code == HTTPStatus.OK
        assert response.data["success"] is True

    def test_on_the_target_gamedays_league_still_needs_gameday_edit(self):
        # the template half passes (A is in P), the gameday is B's
        self.on()
        with self.assertNumQueries(7):
            response = self.apply(self.la, self.assoc_b, self.w.gd_b)
        assert response.status_code == HTTPStatus.FORBIDDEN

    def test_on_the_templates_sharing_level_still_binds_the_admin(self):
        # the gameday half passes (B is la_b's), the template is P's and B is
        # not in P: template.share is refused
        self.on()
        assert self.apply(self.la_b, self.private_b, self.w.gd_b).status_code == 200
        with self.assertNumQueries(5):
            response = self.apply(self.la_b, self.assoc_b, self.w.gd_b)
        assert response.status_code == HTTPStatus.FORBIDDEN

    def test_on_a_global_template_is_the_system_admins(self):
        self.on()
        with self.assertNumQueries(4):
            response = self.apply(self.la, self.global_a, self.w.gd)
        assert response.status_code == HTTPStatus.FORBIDDEN
        assert self.apply(self.sa, self.global_a, self.w.gd).status_code == 200

    def test_on_a_system_admin_applies_across_leagues(self):
        self.on()
        # 42 = 41 + the outbox cascade of the re-created games (F2.2).
        with self.assertNumQueries(42):
            response = self.apply(self.sa, self.assoc_b, self.w.gd_b)
        assert response.status_code == HTTPStatus.OK

    def test_on_a_team_manager_is_refused(self):
        self.on()
        with self.assertNumQueries(4):
            response = self.apply(self.tm, self.assoc_b, self.w.gd)
        assert response.status_code == HTTPStatus.FORBIDDEN

    def test_a_missing_or_unknown_gameday_is_still_the_serializers_400(self):
        self.on()
        with self.assertNumQueries(6):
            response = self.apply(self.la, self.assoc_b, 99999)
        assert response.status_code == HTTPStatus.BAD_REQUEST
        assert "gameday_id" in response.data
        assert (
            self.apply(self.la, self.assoc_b, MISSING).status_code
            == HTTPStatus.BAD_REQUEST
        )

    def test_on_a_system_admins_apply_is_audited(self):
        self.on()
        # 42 = 41 + the outbox cascade of the re-created games (F2.2).
        with self.assertNumQueries(42):
            response = self.apply(self.sa, self.assoc_b, self.w.gd_b)
        assert response.status_code == HTTPStatus.OK
        rows = AuditEvent.objects.filter(action="gameday.edit")
        assert list(rows.values_list("scope_key", "object_ref")) == [
            (f"league:{self.w.b.pk}", f"Gameday:{self.w.gd_b.pk}")
        ]


class TestConfigHint(Base):
    """The config's permissions map is a coarse hint (C-89)."""

    def test_off_the_map_stays_the_legacy_staff_rule(self):
        with self.assertNumQueries(2):
            data = self.config(self.staff).data
        assert data["permissions"] == {
            "template.share": True,
            "template.share_global": True,
            "team.create_mock": True,
        }
        assert self.config(self.la).data["permissions"] == {
            "template.share": False,
            "template.share_global": False,
            "team.create_mock": False,
        }

    def test_on_a_league_admin_holds_the_coarse_share_hint(self):
        self.on()
        with self.assertNumQueries(3):
            data = self.config(self.la).data
        assert data["permissions"] == {
            "template.share": True,
            "template.share_global": False,
            "team.create_mock": False,
        }

    def test_on_a_system_admin_holds_both_share_keys(self):
        self.on()
        with self.assertNumQueries(3):
            data = self.config(self.sa).data
        assert data["permissions"] == {
            "template.share": True,
            "template.share_global": True,
            "team.create_mock": True,
        }

    def test_on_a_plain_user_holds_none(self):
        plain = User.objects.create_user("plain")
        self.on()
        with self.assertNumQueries(3):
            data = self.config(plain).data
        assert data["permissions"] == {
            "template.share": False,
            "template.share_global": False,
            "team.create_mock": False,
        }

    def test_on_a_team_manager_holds_no_share_hint(self):
        self.on()
        with self.assertNumQueries(3):
            data = self.config(self.tm).data
        assert data["permissions"]["template.share"] is False
        assert data["permissions"]["template.share_global"] is False
