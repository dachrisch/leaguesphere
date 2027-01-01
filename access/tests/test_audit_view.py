"""R4-5: the league admins' audit view, sampled denials and purge_audit (R47, D24)."""

from datetime import timedelta
from io import StringIO

from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import SimpleTestCase, override_settings
from django.urls import reverse
from django.utils import timezone, translation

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
            route="/r-b/",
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
        body = response.content.decode()
        assert "Teamkonto" in body  # the seeded row's label
        # UI review #3146 (MEDIUM 9 / HIGH 4): names instead of keys, German
        # action labels, a header row for every table, and a route that wraps
        # at its slashes instead of after every character.
        assert self.w.a.name in body and self.w.x.name in body
        assert "Spieltag bearbeiten und veröffentlichen" in body
        assert "(gameday.edit)" in body
        assert "<th>Route</th>" in body
        assert "/<wbr>r/<wbr>" in body
        assert "gelöschter Benutzer #9" in body

    # query-assertion-exempt: refusal outcomes; the page cost is measured above
    def test_refused_off_and_for_others(self):
        assert self.get(self.tm, self.url()).status_code == 403
        assert self.get(self.la, self.url(self.w.b)).status_code == 403
        set_rollout(league=self.w.a, area="people", mode="shadow")
        assert self.get(self.la, self.url()).status_code == 403

    @override_settings(AUTHZ_CONTEXT=True)
    # query-assertion-exempt: rule outcome; the page cost is measured in test_league_admin_sees_own_league_changes_writes_and_denials
    def test_another_active_league_does_not_narrow_the_audit_page(self):
        self.client.force_login(self.la)
        session = self.client.session
        session["active_league"] = self.w.b.pk
        session.save()
        pin_request_path_caches()
        assert self.client.get(self.url()).status_code == 200


class RouteDisplayTest(SimpleTestCase):
    # query-assertion-exempt: a template filter, no database
    def test_route_wraps_at_slashes_and_stays_escaped(self):
        from access.templatetags.audit_display import wrap_route

        assert wrap_route("access/people/league/<int:pk>/") == (
            "access/<wbr>people/<wbr>league/<wbr>&lt;int:pk&gt;/<wbr>"
        )
        assert wrap_route("<script>alert(1)</script>") == (
            "&lt;script&gt;alert(1)&lt;/<wbr>script&gt;"
        )
        assert wrap_route("") == ""

    # query-assertion-exempt: display helper, no database
    def test_a_deleted_actor_gets_a_readable_name(self):
        from access.views.audit import _actor

        class Row:
            actor = None

            def __init__(self, label):
                self.actor_label = label

        # an earlier test's request may have left another language active
        with translation.override("de"):
            assert _actor(Row("user:9")) == "gelöschter Benutzer #9"
            assert _actor(Row("official:5")) == "Offizielle:r #5"
            assert _actor(Row("")) == "System"


@override_settings(AUTHZ_CONTEXT=True)
class DenialTest(RolesTestBase):
    def test_kernel_refusals_are_sampled_per_actor_and_route(self):
        set_rollout(league=self.w.a, area="rosters", mode="on")
        tm = Actor(user=self.tm)
        # rollout rows, the team's leagues; savepoint, insert, release
        with self.assertNumQueries(5):
            record_denial(tm, "roster.edit", self.w.y, None, "/r/")
        # sampled: the insert the unique constraint refuses, in its savepoint
        # (savepoint, insert, rollback, release)
        with self.assertNumQueries(4):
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
        # the next 10-minute window takes a row again
        from django.db.models import F

        DenialAudit.objects.update(bucket=F("bucket") - 1)
        record_denial(tm, "roster.edit", self.w.y, None, "/r/")
        assert DenialAudit.objects.count() == 4

    def test_legacy_refusals_are_not_recorded(self):
        with self.assertNumQueries(1):  # the rollout rows: rosters is off
            record_denial(Actor(user=self.tm), "roster.edit", self.w.y, None, "/r/")
        assert not DenialAudit.objects.exists()

    def test_hook_guards(self):
        from unittest import mock

        from core.authz.views import DENIALS_ATTR, flush_denials

        class Req:
            path = "/p/"

        with self.assertNumQueries(0):
            hook(Req(), Actor(), "roster.edit", None, None)  # anonymous
            with override_settings(AUTHZ_CONTEXT=False):
                hook(Req(), Actor(user=self.tm), "roster.edit", None, None)
        # buffered on the request, written when flushed (by the middleware)
        request = Req()
        hook(request, Actor(user=self.tm), "roster.edit", None, None)
        assert len(getattr(request, DENIALS_ATTR)) == 1
        assert not flush_denials(Req())  # nothing buffered there
        failing = mock.Mock(side_effect=RuntimeError("boom"))
        register_denial_audit(failing)
        try:
            with self.assertNumQueries(0):
                assert flush_denials(request)
                hook(None, Actor(user=self.tm), "roster.edit", None, None)  # at once
        finally:
            register_denial_audit(record_denial)
        assert failing.call_count == 2
        hook(request, Actor(user=self.tm), "roster.edit", None, None)
        register_denial_audit(None)
        try:
            with self.assertNumQueries(0):
                hook(Req(), Actor(user=self.tm), "roster.edit", None, None)
                assert flush_denials(request)  # recorder gone: dropped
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
            actor_label="u", action="a", scope_key="sys", route="/other/"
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
            actor_label="user:1", action="a", scope_key="sys", route="/x/", bucket=5
        )
        assert str(row) == "user:1 a sys /x/"
        row.save()
        assert DenialAudit.objects.get().bucket == 5  # a given window is kept
        with self.assertRaises(ValueError):
            row.save()


@override_settings(ROOT_URLCONF="access.tests.authz_urls", AUTHZ_CONTEXT=True)
class DenialRouteTest(RolesTestBase):
    def test_sampled_per_url_pattern_not_per_id(self):
        set_rollout(league=self.w.a, area="gamedays", mode="on")
        self.client.force_login(self.tm)
        # session, user, gameday, rollout rows, grants, then the sampled
        # insert in its savepoint (refused the second time)
        for gameday, queries in ((self.w.gd, 8), (self.w.other_gd, 9)):
            pin_request_path_caches()
            with self.assertNumQueries(queries):
                response = self.client.get(f"/api/gamedays/{gameday.pk}/edit/")
            assert response.status_code == 403
        row = DenialAudit.objects.get()
        assert row.route == "api/gamedays/<int:pk>/edit/"
        assert (row.action, row.scope_key) == ("gameday.edit", f"league:{self.w.a.pk}")

    # query-assertion-exempt: the route helper only
    def test_route_falls_back_to_the_path(self):
        from core.authz.views import route_of

        class Req:
            path = "/plain/"

        assert route_of(Req()) == "/plain/"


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


from gamedays.tests.test_game_score import ScoreBase  # noqa: E402
from gamedays.tests.test_season_setup_rbac import SetupBase  # noqa: E402


@override_settings(AUTHZ_CONTEXT=True)
class MiddlewareDenialTest(ScoreBase):
    """The middleware writes denials after the response (R4-5)."""

    # query-assertion-exempt: a full request; the denial rows are the observable
    def test_score_refusal_inside_a_transaction_is_audited_once(self):
        from core.authz import ON

        self.scoring(ON)
        client = self.as_user(self.tm_q)
        for game in (self.w.g1, self.w.g2):  # two ids, one route: one row
            response = client.put(f"/api/game/{game.pk}/setup", {}, format="json")
            assert response.status_code == 403
        row = DenialAudit.objects.get()
        assert row.actor_id == self.tm_q.pk and "setup" in row.route
        assert "<" in row.route  # the URL pattern, not the path

    # query-assertion-exempt: a full request; the denial rows are the observable
    def test_a_404_records_nothing(self):
        from core.authz import ON

        self.scoring(ON)
        response = self.as_user(self.tm_q).put(
            "/api/game/999999/setup", {}, format="json"
        )
        assert response.status_code == 404
        assert not DenialAudit.objects.exists()

    # query-assertion-exempt: a full request; the denial rows are the observable
    def test_nothing_while_every_area_is_off(self):
        response = self.as_user(self.tm_q).put(
            f"/api/game/{self.w.g1.pk}/setup", {}, format="json"
        )
        assert response.status_code in (403, 200, 400)
        assert not DenialAudit.objects.exists()


@override_settings(AUTHZ_CONTEXT=True)
class RaisedForbiddenTest(SetupBase):
    # query-assertion-exempt: a full request; the denial rows are the observable
    def test_a_view_that_raises_403_itself_is_audited(self):
        self.on()
        assert self.assign(self.la, self.w.b, [self.w.z]).status_code == 403
        row = DenialAudit.objects.get()
        assert (row.actor_id, row.action) == (self.la.pk, "-")
        assert row.scope_key in ("sys", f"league:{self.w.a.pk}")
        # sampled: the same route again writes nothing
        assert self.assign(self.la, self.w.b, [self.w.z]).status_code == 403
        assert DenialAudit.objects.count() == 1

    # query-assertion-exempt: a full request; the CSRF refusal is no authorization refusal
    def test_a_csrf_403_is_not_audited(self):
        from django.test import Client

        self.on()
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.la)
        response = client.post("/access/switch-league/", {"league": "a"})
        assert response.status_code == 403
        assert not DenialAudit.objects.exists()


class DecidingActorTest(RolesTestBase):
    def test_only_a_signed_in_actor_with_cached_rollout_rows(self):
        from access.middleware import _deciding_actor

        class Req:
            pass

        visitor, signed_in = Actor(), Actor(user=self.tm)
        visitor.cache["rollout"] = {}
        request = Req()
        request._authz_drf_bound = (visitor, None)
        with self.assertNumQueries(0):
            assert _deciding_actor(request, Actor(user=self.tm)) is None
            signed_in.cache["rollout"] = {}
            assert _deciding_actor(request, signed_in) is signed_in
            assert _deciding_actor(Req(), Actor()) is None
