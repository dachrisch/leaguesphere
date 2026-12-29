"""The implicit active league of a single-league session user.

The header hides the league switcher for an account with only one league, so
the request middleware resolves that league as the active one when the session
names none. A league admin then sees the league-scoped menu entries and can
open object-less pages such as creating a gameday.
"""

from django.contrib.auth.models import User
from django.test import RequestFactory, TestCase, override_settings

from access.middleware import _implicit_league
from access.models import SYSTEM, Grant
from access.service.membership import sole_league_id
from access.service.rollout import set_rollout
from access.tests.world import World
from core.authz import ON, Actor


def _user_with(name, **grant):
    user = User.objects.create_user(name)
    Grant.objects.grant(user, **grant, by=SYSTEM)
    return user


def _fresh_actor(user):
    return Actor(user=User.objects.get(pk=user.pk))


@override_settings(ROOT_URLCONF="access.tests.authz_urls", AUTHZ_CONTEXT=True)
class ImplicitLeagueBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = w = World()
        cls.la = _user_with("implicit-la", preset="LEAGUE_ADMIN", league=w.a)
        cls.la_both = _user_with("implicit-both", preset="LEAGUE_ADMIN", league=w.a)
        Grant.objects.grant(cls.la_both, preset="LEAGUE_ADMIN", league=w.b, by=SYSTEM)
        cls.tm = _user_with("implicit-tm", preset="TEAM_MANAGER", team=w.z)
        cls.sa = _user_with("implicit-sa", preset="SYSTEM_ADMIN")
        cls.coordinator = _user_with(
            "implicit-coordinator", preset="OFFICIALS_COORDINATOR"
        )

    def get(self, user, path):
        self.client.force_login(user)
        return self.client.get(path)


class SoleLeagueIdTest(ImplicitLeagueBase):
    def test_no_area_on_means_no_implicit_league(self):
        assert sole_league_id(_fresh_actor(self.la)) is None

    def test_a_single_league_grant_yields_that_league(self):
        set_rollout(league=self.w.a, area="gamedays", mode=ON)

        assert sole_league_id(_fresh_actor(self.la)) == self.w.a.pk

    def test_two_leagues_yield_no_implicit_league(self):
        set_rollout(league="all", area="gamedays", mode=ON)

        assert sole_league_id(_fresh_actor(self.la_both)) is None

    def test_a_team_grant_resolves_through_its_current_league(self):
        set_rollout(league="all", area="gamedays", mode=ON)

        assert sole_league_id(_fresh_actor(self.tm)) == self.w.b.pk

    def test_a_system_admin_has_no_single_league(self):
        set_rollout(league="all", area="gamedays", mode=ON)

        assert sole_league_id(_fresh_actor(self.sa)) is None

    def test_a_platform_grant_has_no_league_membership(self):
        set_rollout(league="all", area="gamedays", mode=ON)

        assert sole_league_id(_fresh_actor(self.coordinator)) is None


@override_settings(ROOT_URLCONF="access.tests.authz_urls", AUTHZ_CONTEXT=True)
class ImplicitLeagueMiddlewareTest(ImplicitLeagueBase):
    def setUp(self):
        set_rollout(league="all", area="gamedays", mode=ON)
        set_rollout(league="platform", area="misc", mode=ON)

    # query-assertion-exempt: implicit-league outcome; the middleware lookup budget is pinned in test_request_context.py
    def test_a_single_league_admin_gets_the_league_as_active(self):
        assert self.get(self.la, "/probe/").json()["league"] == self.w.a.pk

    # query-assertion-exempt: implicit-league outcome; the middleware lookup budget is pinned in test_request_context.py
    def test_a_single_league_team_manager_gets_the_team_league_as_active(self):
        assert self.get(self.tm, "/probe/").json()["league"] == self.w.b.pk

    # query-assertion-exempt: implicit-league outcome; the middleware lookup budget is pinned in test_request_context.py
    def test_a_two_league_admin_still_has_no_active_league(self):
        assert self.get(self.la_both, "/probe/").json()["league"] is None

    # query-assertion-exempt: implicit-league outcome; the middleware lookup budget is pinned in test_request_context.py
    def test_a_single_league_admin_can_open_create_gameday(self):
        assert self.get(self.la, "/gamedays/gameday/create/").status_code == 200

    # query-assertion-exempt: menu outcome; the page budget is covered by the home tests
    def test_a_single_league_admin_gets_the_league_menu_entries(self):
        body = self.get(self.la, "/home/").content.decode()

        assert 'href="/gamedays/gameday/create/"' in body
        assert 'href="/matchreport/"' in body
        assert 'href="/teammanager/team-leave/"' in body
        assert 'href="/gamedays/gameday/design/"' in body
        assert 'href="/admin/"' not in body

    # query-assertion-exempt: implicit-league outcome; the middleware lookup budget is pinned in test_request_context.py
    def test_an_api_request_keeps_the_explicit_sources_only(self):
        seen = self.get(self.la, "/api/probe/").json()
        assert seen["league"] is None


class ImplicitLeagueHelperTest(ImplicitLeagueBase):
    def request(self, path="/probe/", session=None):
        request = RequestFactory().get(path)
        request.session = {} if session is None else session
        return request

    def test_no_session_or_no_auth_user_is_none(self):
        actor = Actor(user=self.la)
        assert _implicit_league(self.request(session={}), actor) is None
        request = self.request()
        del request.session
        assert _implicit_league(request, actor) is None

    def test_an_anonymous_actor_with_a_session_marker_is_none(self):
        request = self.request(session={"_auth_user_id": "1"})
        assert _implicit_league(request, Actor()) is None

    def test_an_unresolvable_path_is_none(self):
        request = self.request(path="/no/such/page/", session={"_auth_user_id": "1"})
        assert _implicit_league(request, Actor(user=self.la)) is None

    def test_the_switch_endpoint_is_none(self):
        request = self.request(
            path="/access/switch-league/", session={"_auth_user_id": "1"}
        )
        assert _implicit_league(request, Actor(user=self.la)) is None

    def test_a_resolvable_page_returns_the_single_league(self):
        set_rollout(league=self.w.a, area="gamedays", mode=ON)
        request = self.request(session={"_auth_user_id": str(self.la.pk)})
        assert _implicit_league(request, Actor(user=self.la)) == self.w.a.pk
