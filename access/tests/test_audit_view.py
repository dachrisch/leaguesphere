"""R4-5: the league admins' audit view, sampled denials and purge_audit (R47, D24)."""

from datetime import timedelta
from io import StringIO

from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from access.audit import record_denial
from access.models import SYSTEM, AuditEvent, DenialAudit, Grant, RoleAudit
from access.service.rollout import set_rollout
from access.tests.test_roles import RolesTestBase
from core.authz import Actor
from core.authz.views import record_denial as hook, register_denial_audit
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches


class AuditViewTest(RolesTestBase):
    def setUp(self):
        self.on()

    def url(self, league=None):
        return reverse("access-audit-league", kwargs={"pk": (league or self.w.a).pk})

    # query-assertion-exempt: the page is measured through self.get(queries=12)
    def test_league_admin_sees_own_league_changes_writes_and_denials(self):
        Grant.objects.grant(
            self.target, preset="SCOREKEEPER", team=self.w.x, by=self.la
        )
        AuditEvent.objects.create(
            actor_label="user:1",
            action="gameday.edit",
            scope_key=f"league:{self.w.a.pk}",
            object_ref="Gameday:1",
        )
        DenialAudit.objects.create(
            actor_label="user:9",
            action="roster.edit",
            scope_key=f"team:{self.w.x.pk}",
            route="/r/",
        )
        # other league's rows stay out
        Grant.objects.grant(self.target, preset="SCOREKEEPER", team=self.w.z, by=SYSTEM)
        DenialAudit.objects.create(
            actor_label="user:9",
            action="roster.edit",
            scope_key=f"league:{self.w.b.pk}",
            route="/r/",
        )
        # league, rollout, session, user, grants, SLT rows, the teams' leagues,
        # the teams, changes, writes, denials, the league menu
        response = self.get(self.la, self.url(), queries=12)
        assert response.status_code == 200
        scopes = {row.scope_key for row, _ in response.context["changes"]}
        assert f"team:{self.w.z.pk}" not in scopes
        assert f"team:{self.w.x.pk}" in scopes
        assert len(response.context["writes"]) == 1
        assert [r.scope_key for r, _ in response.context["denials"]] == [
            f"team:{self.w.x.pk}"
        ]
        assert "Teamkonto" in response.content.decode()  # the seeded row's label

    # query-assertion-exempt: refusal outcomes; the page cost is measured above
    def test_refused_off_and_for_others(self):
        assert self.get(self.tm, self.url()).status_code == 403
        assert self.get(self.la, self.url(self.w.b)).status_code == 403
        set_rollout(league=self.w.a, area="people", mode="shadow")
        assert self.get(self.la, self.url()).status_code == 403


@override_settings(AUTHZ_CONTEXT=True)
class DenialTest(RolesTestBase):
    def test_kernel_refusals_are_sampled_per_actor_and_route(self):
        set_rollout(league=self.w.a, area="rosters", mode="on")
        tm = Actor(user=self.tm)
        # rollout rows, the team's leagues, the sampling check, insert
        with self.assertNumQueries(4):
            record_denial(tm, "roster.edit", self.w.y, None, "/r/")
        with self.assertNumQueries(1):  # sampled: the check only
            record_denial(tm, "roster.edit", self.w.y, None, "/r/")
        record_denial(tm, "roster.edit", self.w.y, None, "/other/")
        record_denial(Actor(official_id=5), "roster.edit", self.w.y, None, "/r/")
        rows = list(
            DenialAudit.objects.order_by("pk").values_list(
                "actor_label", "route", "scope_key"
            )
        )
        assert rows == [
            (f"user:{self.tm.pk}", "/r/", f"team:{self.w.y.pk}"),
            (f"user:{self.tm.pk}", "/other/", f"team:{self.w.y.pk}"),
            ("official:5", "/r/", f"team:{self.w.y.pk}"),
        ]
        DenialAudit.objects.update(at=timezone.now() - timedelta(minutes=11))
        record_denial(tm, "roster.edit", self.w.y, None, "/r/")
        assert DenialAudit.objects.count() == 4

    def test_legacy_refusals_are_not_recorded(self):
        with self.assertNumQueries(1):  # the rollout rows: rosters is off
            record_denial(Actor(user=self.tm), "roster.edit", self.w.y, None, "/r/")
        assert not DenialAudit.objects.exists()

    def test_hook_guards(self):
        from unittest import mock

        class Req:
            path = "/p/"

        with self.assertNumQueries(0):
            hook(Req(), Actor(), "roster.edit", None, None)  # anonymous
            with override_settings(AUTHZ_CONTEXT=False):
                hook(Req(), Actor(user=self.tm), "roster.edit", None, None)
        failing = mock.Mock(side_effect=RuntimeError("boom"))
        register_denial_audit(failing)
        try:
            with self.assertNumQueries(0):
                hook(Req(), Actor(user=self.tm), "roster.edit", None, None)
        finally:
            register_denial_audit(record_denial)
        failing.assert_called_once()
        register_denial_audit(None)
        try:
            with self.assertNumQueries(0):
                hook(Req(), Actor(user=self.tm), "roster.edit", None, None)
        finally:
            register_denial_audit(record_denial)


class PurgeTest(RolesTestBase):
    def test_retention_twelve_months_and_ninety_days(self):
        now = timezone.now()
        old, recent = now - timedelta(days=366), now - timedelta(days=91)
        DenialAudit.objects.create(
            actor_label="u", action="a", scope_key="sys", route="/"
        )
        DenialAudit.objects.create(
            actor_label="u", action="a", scope_key="sys", route="/"
        )
        DenialAudit.objects.filter(pk=DenialAudit.objects.first().pk).update(at=recent)
        RoleAudit.objects.filter(subject=self.tm).update(at=old)
        out = StringIO()
        call_command("purge_audit", "--dry-run", stdout=out)
        assert "access.DenialAudit: would delete 1" in out.getvalue()
        assert DenialAudit.objects.count() == 2
        out = StringIO()
        # per table: the batch of pks, its delete, the empty next batch (an
        # empty table: the one empty batch)
        with self.assertNumQueries(8):
            call_command("purge_audit", stdout=out)
        assert "access.RoleAudit: deleted 1" in out.getvalue()
        assert DenialAudit.objects.count() == 1
        assert not RoleAudit.objects.filter(subject=self.tm).exists()
        assert RoleAudit.objects.filter(subject=self.la).exists()

    # query-assertion-exempt: model string only
    def test_str(self):
        row = DenialAudit(
            actor_label="user:1", action="a", scope_key="sys", route="/x/"
        )
        assert str(row) == "user:1 a sys /x/"
        row.save()
        with self.assertRaises(ValueError):
            row.save()


@override_settings(ROOT_URLCONF="access.tests.authz_urls", AUTHZ_CONTEXT=True)
class DenialRouteTest(RolesTestBase):
    def test_sampled_per_url_pattern_not_per_id(self):
        set_rollout(league=self.w.a, area="gamedays", mode="on")
        self.client.force_login(self.tm)
        # session, user, gameday, rollout rows, grants, the sampling check,
        # then the insert the first time only
        for gameday, queries in ((self.w.gd, 7), (self.w.other_gd, 6)):
            pin_request_path_caches()
            with self.assertNumQueries(queries):
                response = self.client.get(f"/api/gamedays/{gameday.pk}/edit/")
            assert response.status_code == 403
        row = DenialAudit.objects.get()
        assert row.route == "api/gamedays/<int:pk>/edit/"
        assert (row.action, row.scope_key) == ("gameday.edit", f"league:{self.w.a.pk}")

    # query-assertion-exempt: the route helper only
    def test_route_falls_back_to_the_path(self):
        from core.authz.views import _route

        class Req:
            path = "/plain/"

        assert _route(Req()) == "/plain/"


class LinkRowsTest(RolesTestBase):
    def test_audit_view_shows_join_link_rows(self):
        set_rollout(league=self.w.a, area="all", mode="on")
        from access.service import join

        link, _ = join.create(Actor(user=self.tm), self.w.x, "SCOREKEEPER")
        join.revoke(Actor(user=self.tm), self.w.x, link.pk)
        response = self.get(
            self.la,
            reverse("access-audit-league", kwargs={"pk": self.w.a.pk}),
            queries=12,
        )
        sources = [row.source for row, _ in response.context["changes"]]
        assert "join_create" in sources and "join_revoke" in sources
        body = response.content.decode()
        assert (
            "Beitrittslink erstellt" in body and "Beitrittslink zurückgezogen" in body
        )
