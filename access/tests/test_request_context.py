"""R1-7: the request actor and the active league (R13, R14, R17)."""

import pytest
from django.contrib.auth.models import User
from django.test import (
    Client,
    RequestFactory,
    SimpleTestCase,
    TestCase,
    override_settings,
)
from knox.models import AuthToken
from rest_framework.request import Request
from rest_framework.test import APIRequestFactory

from access.authentication import OfficialSessionAuthentication
from access.middleware import league_sources, provisional_actor

from core.authz import ANONYMOUS, active_league, current_actor
from gamedays.models import League
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from officials.constants import MOODLE_LOGGED_IN_USER, MOODLE_REMEMBER_COOKIE

HEADER = "HTTP_X_LEAGUESPHERE_LEAGUE"
CSRF = "a" * 32
OFFICIAL = 42  # the session's acting official; the context never loads the row


@override_settings(ROOT_URLCONF="access.tests.authz_urls", AUTHZ_CONTEXT=True)
class ContextBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.dffl = League.objects.create(name="DFFL", slug="dffl")
        cls.dffl2 = League.objects.create(name="DFFL2", slug="dffl2")
        cls.user = User.objects.create_user("tm", password="pw")

    def setUp(self):
        # pin the db-guard and maintenance caches: their queries are not authz's,
        # and a warm-up request can outlast their 10 s TTL under CI load
        pin_request_path_caches()

    def tearDown(self):
        # nothing a request set may survive it (R17)
        assert current_actor() is ANONYMOUS
        assert active_league() is None

    def session(self, client=None, **values):
        client = client or self.client
        session = client.session
        session.update(values)
        session.save()
        return client

    def moodle(self, client=None):
        return self.session(client, **{MOODLE_LOGGED_IN_USER: OFFICIAL})

    def token(self):
        return AuthToken.objects.create(self.user)[1]


class TestActor(ContextBase):
    def test_anonymous_is_an_empty_actor(self):
        with self.assertNumQueries(0):
            seen = self.client.get("/probe/").json()
        assert seen == {
            "user": None,
            "official": None,
            "anonymous": True,
            "league": None,
        }

    def test_session_user(self):
        self.client.force_login(self.user)
        # the session and the user: Django's own two queries, plus the rollout
        # rows of the implicit single-league lookup (the user holds no grant)
        with self.assertNumQueries(3):
            seen = self.client.get("/probe/").json()
        assert seen["user"] == self.user.pk
        assert seen["official"] is None

    def test_moodle_session_without_user_is_an_official_actor(self):
        self.moodle()
        with self.assertNumQueries(1):  # the session
            seen = self.client.get("/probe/").json()
        assert seen == {
            "user": None,
            "official": OFFICIAL,
            "anonymous": False,
            "league": None,
        }

    def test_user_with_moodle_session_carries_both(self):
        self.client.force_login(self.user)
        self.moodle()
        with self.assertNumQueries(
            3
        ):  # session, user, the implicit league rollout rows
            seen = self.client.get("/probe/").json()
        assert (seen["user"], seen["official"]) == (self.user.pk, OFFICIAL)

    def test_flag_off_sets_no_context(self):
        self.client.force_login(self.user)
        with override_settings(AUTHZ_CONTEXT=False):
            with self.assertNumQueries(0):
                seen = self.client.get("/probe/").json()
        assert seen == {
            "user": None,
            "official": None,
            "anonymous": True,
            "league": None,
        }

    def test_context_is_reset_after_an_exception(self):
        self.client.force_login(self.user)
        # the session, its user, and the rollout rows of the implicit
        # single-league lookup
        with self.assertNumQueries(3):
            with pytest.raises(RuntimeError):
                self.client.get("/boom/")
        assert current_actor() is ANONYMOUS
        assert active_league() is None


class TestLeagueSources(ContextBase):
    def test_url_kwarg(self):
        with self.assertNumQueries(1):  # the slug
            seen = self.client.get("/leagues/dffl/probe/").json()
        assert seen["league"] == self.dffl.pk

    def test_unknown_url_slug_is_404(self):
        with self.assertNumQueries(2):  # the slug, then the 404 page's league menu
            assert self.client.get("/leagues/nope/probe/").status_code == 404

    def test_session_active_league(self):
        self.session(active_league=self.dffl2.pk)
        with self.assertNumQueries(1):  # the session; the id needs no lookup
            seen = self.client.get("/probe/").json()
        assert seen["league"] == self.dffl2.pk

    def test_session_value_that_is_not_an_id_is_no_source(self):
        self.session(active_league="dffl")
        with self.assertNumQueries(1):
            assert self.client.get("/probe/").json()["league"] is None

    def test_url_overrides_session(self):
        self.session(active_league=self.dffl2.pk)
        with self.assertNumQueries(2):
            seen = self.client.get("/leagues/dffl/probe/").json()
        assert seen["league"] == self.dffl.pk

    def test_no_source_no_league(self):
        with self.assertNumQueries(0):
            assert self.client.get("/probe/").json()["league"] is None

    def test_header_is_ignored_without_a_token(self):
        self.client.force_login(self.user)
        # session, user, the implicit single-league rollout rows; no slug lookup
        with self.assertNumQueries(3):
            seen = self.client.get("/probe/", **{HEADER: "dffl"}).json()
        assert seen["league"] is None

    def test_no_body_or_query_parameter_source(self):
        with self.assertNumQueries(0):
            seen = self.client.get(
                "/probe/", {"league_slug": "dffl", "league": "dffl"}
            ).json()
        assert seen["league"] is None


class TestApi(ContextBase):
    def test_knox_token_user_is_the_actor(self):
        token = self.token()
        # knox's own two queries (the token with its user, then the user's
        # tokens); no header, so no slug lookup
        with self.assertNumQueries(2):
            seen = self.client.get(
                "/api/probe/", HTTP_AUTHORIZATION=f"Token {token}"
            ).json()
        assert seen["user"] == self.user.pk
        assert seen["anonymous"] is False

    def test_token_header_names_the_league(self):
        token = self.token()
        with self.assertNumQueries(3):  # knox's two, the slug
            seen = self.client.get(
                "/api/probe/", HTTP_AUTHORIZATION=f"Token {token}", **{HEADER: "dffl"}
            ).json()
        assert seen["league"] == self.dffl.pk

    def test_token_keyword_is_case_insensitive(self):
        # knox accepts `token ...` as well; its header must count too
        token = self.token()
        with self.assertNumQueries(3):  # knox's two, the slug
            seen = self.client.get(
                "/api/probe/", HTTP_AUTHORIZATION=f"token {token}", **{HEADER: "dffl"}
            ).json()
        assert seen["league"] == self.dffl.pk

    def test_token_header_agreeing_with_url(self):
        token = self.token()
        with self.assertNumQueries(3):  # one query for both slugs
            seen = self.client.get(
                "/api/leagues/dffl/probe/",
                HTTP_AUTHORIZATION=f"Token {token}",
                **{HEADER: "dffl"},
            ).json()
        assert seen["league"] == self.dffl.pk

    def test_conflicting_sources_are_403_and_audited(self):
        token = self.token()
        with self.assertLogs("authz.audit", "WARNING") as logs:
            with self.assertNumQueries(3):
                response = self.client.get(
                    "/api/leagues/dffl/probe/",
                    HTTP_AUTHORIZATION=f"Token {token}",
                    **{HEADER: "dffl2"},
                )
        assert response.status_code == 403
        assert "tenant_source_conflict" in logs.output[0]
        assert "url=dffl header=dffl2" in logs.output[0]

    def test_unknown_header_league_is_404(self):
        token = self.token()
        with self.assertNumQueries(3):
            response = self.client.get(
                "/api/probe/", HTTP_AUTHORIZATION=f"Token {token}", **{HEADER: "nope"}
            )
        assert response.status_code == 404

    def test_session_request_ignores_the_header(self):
        self.client.force_login(self.user)
        self.session(active_league=self.dffl2.pk)
        with self.assertNumQueries(3):  # the URL slug, session, user
            seen = self.client.get(
                "/api/leagues/dffl/probe/", **{HEADER: "dffl2"}
            ).json()
        assert seen["league"] == self.dffl.pk
        assert seen["user"] == self.user.pk

    def test_session_league_on_an_api_request(self):
        self.client.force_login(self.user)
        self.session(active_league=self.dffl2.pk)
        with self.assertNumQueries(2):
            assert self.client.get("/api/probe/").json()["league"] == self.dffl2.pk

    def test_anonymous_api_request(self):
        with self.assertNumQueries(0):
            seen = self.client.get("/api/probe/").json()
        assert seen["anonymous"] is True

    def test_flag_off_sets_no_context(self):
        token = self.token()
        with override_settings(AUTHZ_CONTEXT=False):
            with self.assertNumQueries(2):  # knox's own
                seen = self.client.get(
                    "/api/probe/", HTTP_AUTHORIZATION=f"Token {token}"
                ).json()
        assert seen["anonymous"] is True

    def test_context_is_reset_after_an_exception_in_the_view(self):
        token = self.token()
        with self.assertNumQueries(2):  # knox's own
            with pytest.raises(RuntimeError):
                self.client.get("/api/boom/", HTTP_AUTHORIZATION=f"Token {token}")
        assert current_actor() is ANONYMOUS


class TestOfficialSession(ContextBase):
    def setUp(self):
        super().setUp()
        self.client = Client(enforce_csrf_checks=True)

    def test_session_official_needs_a_csrf_checked_authenticator(self):
        # the default classes (Knox, session) admit no Moodle-only referee:
        # DRF views are CSRF-exempt, so the cookie alone makes no official
        self.moodle()
        with self.assertNumQueries(1):
            seen = self.client.post("/api/plain/").json()
        assert seen["official"] is None
        assert seen["anonymous"] is True

    def test_session_user_keeps_the_session_official(self):
        self.client.force_login(self.user)
        self.moodle()
        self.client.cookies["csrftoken"] = CSRF
        with self.assertNumQueries(2):
            seen = self.client.post("/api/plain/", HTTP_X_CSRFTOKEN=CSRF).json()
        assert (seen["user"], seen["official"]) == (self.user.pk, OFFICIAL)

    def test_moodle_only_referee_is_an_official_actor(self):
        self.moodle()
        with self.assertNumQueries(1):
            seen = self.client.get("/api/probe/").json()
        assert seen == {
            "user": None,
            "official": OFFICIAL,
            "anonymous": False,
            "league": None,
        }

    def test_write_without_csrf_token_is_refused(self):
        self.moodle()
        with self.assertNumQueries(1):
            response = self.client.post("/api/probe/")
        assert response.status_code == 403
        assert "CSRF" in response.json()["detail"]

    def test_write_with_csrf_token_is_admitted(self):
        self.moodle()
        self.client.cookies["csrftoken"] = CSRF
        with self.assertNumQueries(1):
            response = self.client.post("/api/probe/", HTTP_X_CSRFTOKEN=CSRF)
        assert response.status_code == 200
        assert response.json()["official"] == OFFICIAL

    def test_requests_never_rotate_the_remember_cookie(self):
        # "parallel scorecard requests never rotate the cookie": no request
        # outside the self-service entry views restores the session, so there
        # is no rotation for parallel requests to race on
        # a remembered referee whose session has no official yet: only the
        # self-service entry views restore it (and rotate the cookie)
        self.client.cookies[MOODLE_REMEMBER_COOKIE] = "remembered"
        session_key = self.session().session.session_key
        for url in ("/api/probe/", "/probe/", "/api/probe/"):
            with self.assertNumQueries(1):
                response = self.client.get(url)
            assert MOODLE_REMEMBER_COOKIE not in response.cookies
            assert response.json()["official"] is None
        assert self.client.session.session_key == session_key
        assert self.client.cookies[MOODLE_REMEMBER_COOKIE].value == "remembered"


class TestWithoutMiddlewareState(SimpleTestCase):
    """Requests that never passed the session or auth middleware."""

    def test_actor_without_session_or_user(self):
        actor = provisional_actor(RequestFactory().get("/"))
        assert actor.is_anonymous
        assert actor.official_id is None

    def test_league_without_session(self):
        with override_settings(ROOT_URLCONF="access.tests.authz_urls"):
            assert league_sources(RequestFactory().get("/probe/")).league(False) is None

    def test_unresolvable_path_has_no_url_source(self):
        with override_settings(ROOT_URLCONF="access.tests.authz_urls"):
            assert league_sources(RequestFactory().get("/nowhere/")).url_slug is None

    def test_official_authentication_needs_a_session(self):
        request = APIRequestFactory().get("/")
        assert OfficialSessionAuthentication().authenticate(Request(request)) is None

    def test_official_authentication_leaves_users_to_session_auth(self):
        request = APIRequestFactory().get("/")
        request.user = User(pk=1)
        request.session = {MOODLE_LOGGED_IN_USER: OFFICIAL}
        assert OfficialSessionAuthentication().authenticate(Request(request)) is None
