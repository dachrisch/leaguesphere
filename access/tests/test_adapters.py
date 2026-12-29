"""R1-5: the DRF, view and template adapters (R31, R34, R35)."""

from unittest import mock

from django.contrib.auth.models import User
from django.template import Context, RequestContext, Template
from django.test import Client, RequestFactory, TestCase, override_settings
from knox.models import AuthToken

from access.context_processors import authz
from access.models import LeagueRollout
from access.tests.world import World
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from core.authz import ANONYMOUS, ON, Actor, adapters, authz_scope
from core.authz.adapters import check
from core.authz.errors import REFUSED_DETAIL
from core.authz.views import actor_for

HEADER = "HTTP_X_LEAGUESPHERE_LEAGUE"


def counting():
    """Patch the kernel call of the adapters and count it."""
    return mock.patch.object(adapters, "can", wraps=adapters.can)


@override_settings(ROOT_URLCONF="access.tests.authz_urls", AUTHZ_CONTEXT=True)
class AdapterBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()
        cls.la = cls.w.user_with("la", preset="LEAGUE_ADMIN", league=cls.w.a).user
        cls.tm = cls.w.user_with("tm", preset="TEAM_MANAGER", team=cls.w.x).user
        cls.staff = User.objects.create_user("staff", is_staff=True)

    def setUp(self):
        pin_request_path_caches()  # their queries are not the adapters'

    def switch_on(self, league, area="gamedays"):
        LeagueRollout.objects.filter(league=league, area=area).update(mode=ON)


class TestCanPermission(AdapterBase):
    def test_league_admin_may_edit_a_gameday_of_the_league(self):
        self.client.force_login(self.la)
        with counting() as can:
            # session, user, gameday, grants
            with self.assertNumQueries(4):
                response = self.client.get(f"/api/gamedays/{self.w.gd.pk}/edit/")
        assert response.status_code == 200
        # the view checks its gameday twice: one kernel call
        assert can.call_count == 1

    def test_team_manager_may_not(self):
        self.client.force_login(self.tm)
        # + the rollout rows: does the refusal offer a request (R4-7)?
        with self.assertNumQueries(5):
            response = self.client.get(f"/api/gamedays/{self.w.gd.pk}/edit/")
        assert response.status_code == 403
        assert response.json()["detail"] == REFUSED_DETAIL

    def test_anonymous_is_asked_to_authenticate(self):
        with self.assertNumQueries(1):  # the gameday; no grant query
            response = self.client.get(f"/api/gamedays/{self.w.gd.pk}/edit/")
        assert response.status_code == 401

    def test_anonymous_published_read_short_circuits(self):
        with counting() as can:
            with self.assertNumQueries(1):  # the gameday only
                response = self.client.get(f"/api/gamedays/{self.w.gd.pk}/read/")
        assert response.status_code == 200
        assert can.call_count == 1

    def test_anonymous_draft_read_is_refused(self):
        with self.assertNumQueries(1):
            response = self.client.get(f"/api/gamedays/{self.w.draft.pk}/read/")
        assert response.status_code == 401

    def test_legacy_decides_while_the_area_is_off(self):
        self.client.force_login(self.la)
        # session, user, gameday, rollout rows: the kernel is not asked
        with counting() as can, self.assertNumQueries(4):
            response = self.client.get(f"/api/gamedays/{self.w.gd.pk}/legacy/")
        assert response.status_code == 403
        assert can.call_count == 0

    def test_kernel_decides_once_the_area_is_on(self):
        self.switch_on(self.w.a)
        self.client.force_login(self.la)
        with self.assertNumQueries(5):  # session, user, gameday, rollout, grants
            response = self.client.get(f"/api/gamedays/{self.w.gd.pk}/legacy/")
        assert response.status_code == 200

    def test_legacy_object_rule_kept_without_per_object(self):
        # legacy AllowAny & OwnerOnly: only the author, while the area is off
        self.client.force_login(self.la)
        # session, user, rollout rows (once per request), gameday
        with self.assertNumQueries(4):
            response = self.client.get(f"/api/gamedays/{self.w.gd.pk}/owner/")
        assert response.status_code == 403
        self.client.force_login(self.w.author)
        with self.assertNumQueries(4):
            response = self.client.get(f"/api/gamedays/{self.w.gd.pk}/owner/")
        assert response.status_code == 200

    def test_without_a_legacy_object_rule_has_permission_decides(self):
        self.client.force_login(self.tm)
        with self.assertNumQueries(4):
            response = self.client.get(f"/api/gamedays/{self.w.gd.pk}/plain/")
        assert response.status_code == 200  # legacy AllowAny, area off

    def test_create_uses_the_token_header_league(self):
        token = AuthToken.objects.create(self.la)[1]
        auth = {"HTTP_AUTHORIZATION": f"Token {token}"}
        # knox's two, the slug, the grants
        with self.assertNumQueries(4):
            ok = self.client.get("/api/gamedays/new/", **auth, **{HEADER: "a"})
        # + the rollout rows: does the refusal offer a request (R4-7)?
        with self.assertNumQueries(5):
            other = self.client.get("/api/gamedays/new/", **auth, **{HEADER: "b"})
        assert (ok.status_code, other.status_code) == (200, 403)

    def test_kernel_without_object_and_without_legacy(self):
        # decided in has_permission (no object, the session's league); the
        # object checks then pass
        self.client.force_login(self.la)
        session = self.client.session
        session["active_league"] = self.w.a.pk
        session.save()
        with (
            counting() as can,
            self.assertNumQueries(4),
        ):  # session, user, grants, gameday
            response = self.client.get(f"/api/gamedays/{self.w.gd.pk}/kernel/")
        assert response.status_code == 200
        assert can.call_count == 1

    def test_per_object_legacy_still_refuses_the_anonymous(self):
        with self.assertNumQueries(0):
            response = self.client.get(f"/api/gamedays/{self.w.gd.pk}/authenticated/")
        assert response.status_code == 401

    def test_per_object_signed_in_reaches_the_legacy_object_check(self):
        self.client.force_login(self.tm)
        with self.assertNumQueries(4):  # session, user, gameday, rollout rows
            response = self.client.get(f"/api/gamedays/{self.w.gd.pk}/authenticated/")
        assert response.status_code == 200  # IsAuthenticated, area off

    def test_list_route_is_decided_without_an_object(self):
        self.client.force_login(self.tm)
        with self.assertNumQueries(3):  # session, user, rollout rows
            assert self.client.get("/api/gamedays/").status_code == 200
        self.switch_on(self.w.a)
        session = self.client.session
        session["active_league"] = self.w.a.pk
        session.save()
        # on: the kernel, without an object; a team manager edits no league.
        # + the sampled denial row (R4-5): savepoint, insert, release
        with self.assertNumQueries(7):  # session, user, rollout, grants, 3
            assert self.client.get("/api/gamedays/").status_code == 403

    def test_collection_action_keeps_the_legacy_route_guard(self):
        # a detail=False action never reaches an object check: the legacy class
        # (DenyAll) must still refuse while the area is off
        self.client.force_login(self.la)
        with self.assertNumQueries(3):  # session, user, rollout rows
            assert self.client.get("/api/gamedays/recent/").status_code == 403

    def test_detail_action_is_decided_on_its_object(self):
        # detail=True defers to the object check: the gameday is loaded, then
        # the legacy pair (DenyAll) refuses while the area is off
        self.client.force_login(self.la)
        with self.assertNumQueries(4):  # session, user, gameday, rollout rows
            response = self.client.get(f"/api/gamedays/{self.w.gd.pk}/publish/")
        assert response.status_code == 403

    def test_hand_wired_viewset_keeps_the_legacy_route_guard(self):
        # as_view() without detail=: view.detail is None, the route is not known
        # to be objectless, and no object check runs; DenyAll still refuses
        self.client.force_login(self.la)
        with self.assertNumQueries(3):  # session, user, rollout rows
            assert self.client.get("/api/gamedays/recent-bare/").status_code == 403

    def test_token_user_without_the_mixin(self):
        # the probe view has no AuthzContextMixin: CanPermission rebuilds the
        # actor from the authenticated request, so the token user's grants count
        token = AuthToken.objects.create(self.la)[1]
        with self.assertNumQueries(4):  # knox's two, gameday, grants
            response = self.client.get(
                f"/api/gamedays/{self.w.gd.pk}/edit/",
                HTTP_AUTHORIZATION=f"Token {token}",
            )
        assert response.status_code == 200

    def test_works_with_the_flag_off(self):
        self.client.force_login(self.la)
        with override_settings(AUTHZ_CONTEXT=False):
            with self.assertNumQueries(4):
                response = self.client.get(f"/api/gamedays/{self.w.gd.pk}/edit/")
        assert response.status_code == 200


class TestCanRequiredMixin(AdapterBase):
    def test_allowed(self):
        self.client.force_login(self.la)
        # session, user, gameday, grants, the implicit single-league lookup
        with self.assertNumQueries(5):
            response = self.client.get(f"/pages/gamedays/{self.w.gd.pk}/edit/")
        assert response.status_code == 200

    def test_refused_user_gets_403(self):
        self.client.force_login(self.tm)
        # session, gameday, user, grants, the 403 page's league menu
        # + rollout rows: the header's switcher check (R6-2); this view never read them
        with self.assertNumQueries(6):
            response = self.client.get(f"/pages/gamedays/{self.w.gd.pk}/edit/")
        assert response.status_code == 403

    def test_anonymous_goes_to_the_login(self):
        with self.assertNumQueries(1):  # the gameday
            response = self.client.get(f"/pages/gamedays/{self.w.gd.pk}/edit/")
        assert response.status_code == 302
        assert "next=" in response["Location"]

    def test_anonymous_missing_object_goes_to_the_login(self):
        # not a 500, and the same answer as for an existing object (no oracle)
        with self.assertNumQueries(1):  # the lookup
            response = self.client.get("/pages/gamedays/999999/edit/")
        assert response.status_code == 302
        assert "next=" in response["Location"]

    def test_get_object_or_404_and_malformed_pk_go_to_the_login(self):
        for url in ("/pages/gamedays/999999/edit-404/", "/pages/gamedays/x/edit-404/"):
            with self.assertNumQueries(1 if "999999" in url else 0):  # the lookup
                response = self.client.get(url)
            assert response.status_code == 302, url

    def test_signed_in_missing_object_is_404(self):
        self.client.force_login(self.la)
        # session, lookup, user, the 404 page's menu
        # + rollout rows: the header's switcher check (R6-2); this view never read them
        with self.assertNumQueries(5):
            assert self.client.get("/pages/gamedays/999999/edit/").status_code == 404

    def test_official_actor_gets_403_not_the_login(self):
        session = self.client.session
        session["moodle_logged_in_user"] = self.w.official.pk
        session.save()
        # session, gameday, the signup check
        # + the rollout rows: does the refusal offer a request (R4-7)?
        with self.assertNumQueries(4):
            response = self.client.get(f"/pages/gamedays/{self.w.gd.pk}/edit/")
        assert response.status_code == 403

    def test_legacy_check_decides_while_off(self):
        self.client.force_login(self.staff)
        with self.assertNumQueries(3):  # session, rollout rows, user
            assert self.client.get("/pages/gamedays/new/").status_code == 200
        self.client.force_login(self.la)
        # the 403 page adds its league menu
        with self.assertNumQueries(4):
            assert self.client.get("/pages/gamedays/new/").status_code == 403

    def test_actor_without_the_middleware(self):
        self.client.force_login(self.la)
        with override_settings(AUTHZ_CONTEXT=False):
            with self.assertNumQueries(4):
                response = self.client.get(f"/pages/gamedays/{self.w.gd.pk}/edit/")
        assert response.status_code == 200


class TestTemplateTag(AdapterBase):
    TEMPLATE = (
        "{% load access %}"
        '{% can "gameday.edit" gd as a %}{% can "gameday.edit" gd as b %}'
        '{% can "gameday.edit" other as c %}{{ a }} {{ b }} {{ c }}'
    )

    def render(self, source, user, **values):
        request = RequestFactory().get("/")
        request.user = user
        return Template(source).render(RequestContext(request, values))

    def test_once_per_object(self):
        # the site's league menu (a context processor), the rollout rows (the
        # "Rollen verwalten" entry, R4-1), the grants
        with counting() as can, self.assertNumQueries(3):
            out = self.render(self.TEMPLATE, self.la, gd=self.w.gd, other=self.w.gd_b)
        assert out == "True True False"
        assert can.call_count == 2

    def test_kernel_and_legacy_answers_are_memoised_apart(self):
        source = (
            '{% load access %}{% can "gameday.edit" gd as a %}'
            '{% can "gameday.edit" gd legacy=True as b %}{{ a }} {{ b }}'
        )
        with self.assertNumQueries(3):  # league menu, grants, rollout rows
            assert self.render(source, self.tm, gd=self.w.gd) == "False True"

    def test_two_legacy_checks_are_not_memoised_together(self):
        source = (
            '{% load access %}{% can "gameday.edit" gd legacy=True as a %}'
            '{% can "gameday.edit" gd legacy=False as b %}{{ a }} {{ b }}'
        )
        with self.assertNumQueries(2):  # league menu, rollout rows
            assert self.render(source, self.tm, gd=self.w.gd) == "True False"

    def test_legacy_value_while_off(self):
        source = '{% load access %}{% can "gameday.edit" gd legacy=flag as a %}{{ a }}'
        with self.assertNumQueries(2):  # league menu, the rollout rows
            assert self.render(source, self.tm, gd=self.w.gd, flag=True) == "True"

    def test_explicit_league(self):
        source = '{% load access %}{% can "gameday.create" league=lg as a %}{{ a }}'
        with self.assertNumQueries(3):  # league menu, rollout rows (R4-1), grants
            assert self.render(source, self.la, lg=self.w.a) == "True"

    def test_without_a_request_uses_the_context_actor(self):
        source = '{% load access %}{% can "gameday.read" gd as a %}{{ a }}'
        with self.assertNumQueries(0):
            out = Template(source).render(Context({"gd": self.w.gd}))
        assert out == "True"


class TestContextProcessor(AdapterBase):
    def test_lazy_actor_and_league(self):
        request = RequestFactory().get("/")
        request.user = self.la
        with self.assertNumQueries(0):
            values = authz(request)
            assert values["authz_actor"].user_id == self.la.pk
            assert values["authz_league"] is not None  # a lazy None
            assert not values["authz_league"]


class TestCheck(TestCase):
    def test_anonymous_singleton_keeps_no_memo(self):
        with counting() as can:
            with self.assertNumQueries(0):
                assert check(ANONYMOUS, "standings.read")
                assert check(ANONYMOUS, "standings.read")
        assert can.call_count == 2

    def test_object_without_pk_is_not_memoised(self):
        actor = Actor()
        unsaved = World.__new__(World)  # any object without a pk
        with counting() as can:
            with self.assertNumQueries(0):
                check(actor, "standings.read", unsaved)
                check(actor, "standings.read", unsaved)
        assert can.call_count == 2

    def test_actor_for_reads_the_middleware_context(self):
        request = RequestFactory().get("/")
        setattr(request, "authz_league_sources", object())
        actor = Actor(official_id=3)
        with authz_scope(actor, 9), self.assertNumQueries(0):
            assert actor_for(request) == (actor, 9)
