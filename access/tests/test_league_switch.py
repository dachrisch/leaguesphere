"""R6-2: the league switcher, the session's active league and the boot payload.

R13 (the session is the third league source), R59 (the SPA's tenant comes from
its boot payload), R62 (the switcher is the only way to change it, persists to
the session and clears the caches).
"""

import json

from django.contrib.auth.models import AnonymousUser, User
from django.core.cache import cache
from django.middleware.csrf import get_token
from django.template.loader import render_to_string
from django.test import Client, RequestFactory, TestCase, override_settings

from access.middleware import AuthzContextMiddleware
from access.models import SYSTEM, Grant, LeagueRollout
from access.tests.world import World
from core.authz.sources import SESSION_KEY
from gamedays.models import League
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches

SWITCH = "/access/switch-league/"
PERMISSIONS = "/api/me/permissions/"
HEADER = "includes/site_header.html"
BOOT = "includes/league_boot.html"
# the error page's context processors (the league menu): one query
ERROR_PAGE = 1
# session, user, grants, the UNION, then the session save (savepoint, update, release)
SWITCHED = 7
# session, user, grants, the UNION, then the 403/404 page and its header's
# switcher check (the rollout rows: this view never read them)
REFUSED = 4 + ERROR_PAGE + 1


class SwitchBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()
        cls.la = User.objects.create_user("la")
        for league in (cls.w.a, cls.w.b):
            Grant.objects.grant(cls.la, preset="LEAGUE_ADMIN", league=league, by=SYSTEM)
        cls.league_c = League.objects.create(name="C")  # nobody here is in it
        cls.only_a = cls.user("only-a", preset="LEAGUE_ADMIN", league=cls.w.a)
        cls.tm_z = cls.user("tm-z", preset="TEAM_MANAGER", team=cls.w.z)
        cls.sa = cls.user("sa", preset="SYSTEM_ADMIN")
        # team X (league A) and league admin of B: member of A and B
        cls.tm_x_la_b = cls.user("tm-x", preset="TEAM_MANAGER", team=cls.w.x)
        Grant.objects.grant(
            cls.tm_x_la_b, preset="LEAGUE_ADMIN", league=cls.w.b, by=SYSTEM
        )

    @staticmethod
    def user(name, **grant):
        user = User.objects.create_user(name)
        Grant.objects.grant(user, **grant, by=SYSTEM)
        return user

    def setUp(self):
        Client().get(PERMISSIONS)  # warm the db-guard and maintenance caches
        cache.clear()  # cold header caches (rollout, access count, bell count)
        pin_request_path_caches()  # fresh for the counted request, whatever ran before

    def switch(self, queries, **data):
        with self.assertNumQueries(queries):
            return self.client.post(SWITCH, data)


@override_settings(AUTHZ_CONTEXT=True)
class TestSwitchView(SwitchBase):
    @override_settings(AUTHZ_CONTEXT=False)
    def test_off_the_route_is_404(self):
        self.client.force_login(self.la)
        # refused before the view: the 404 page's header loads session and user
        with self.assertNumQueries(2 + ERROR_PAGE):
            response = self.client.post(SWITCH, {"league": "a"})
        assert response.status_code == 404
        assert SESSION_KEY not in self.client.session

    @override_settings(ROOT_URLCONF="access.tests.authz_urls")
    def test_next_naming_a_league_goes_home(self):
        # going back to /leagues/a/... would undo a switch to b (the URL beats the session)
        self.client.force_login(self.la)
        response = self.switch(SWITCHED, league="b", next="/leagues/a/probe/?x=1")
        assert response["Location"] == "/"
        assert self.client.session[SESSION_KEY] == self.w.b.pk

    def test_next_that_is_no_page_goes_home(self):
        self.client.force_login(self.la)
        response = self.switch(SWITCHED, league="a", next="/no/such/page/")
        assert response["Location"] == "/"

    def test_switch_writes_the_session_and_clears_the_caches(self):
        self.client.force_login(self.la)
        # session, user, grants, the UNION, the session save (savepoint, update, release)
        response = self.switch(SWITCHED, league="b", next="/gamedays/")
        assert response.status_code == 303
        assert response["Location"] == "/gamedays/"
        assert response["Clear-Site-Data"] == '"cache"'
        assert self.client.session[SESSION_KEY] == self.w.b.pk

    def test_an_empty_league_clears_the_active_league(self):
        self.client.force_login(self.la)
        self.switch(SWITCHED, league="a")
        response = self.switch(5, league="")  # session, user, the session save
        assert response.status_code == 303
        assert response["Clear-Site-Data"] == '"cache"'
        assert SESSION_KEY not in self.client.session

    def test_an_unsafe_next_goes_home(self):
        self.client.force_login(self.la)
        response = self.switch(SWITCHED, league="a", next="https://evil.example/")
        assert response["Location"] == "/"

    def test_get_cannot_switch(self):
        self.client.force_login(self.la)
        with self.assertNumQueries(2):  # session, user (the login check runs first)
            response = self.client.get(SWITCH, {"league": "b"})
        assert response.status_code == 405
        assert SESSION_KEY not in self.client.session

    def test_a_post_without_the_csrf_token_cannot_switch(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.la)
        # refused by the CSRF check before the view, with Django's plain page; the
        # authz middleware has read the session's league by then
        with self.assertNumQueries(1):
            response = client.post(SWITCH, {"league": "b"})
        assert response.status_code == 403
        assert SESSION_KEY not in client.session

    def test_the_anonymous_cannot_switch(self):
        with self.assertNumQueries(ERROR_PAGE):
            response = self.client.post(SWITCH, {"league": "a"})
        assert response.status_code == 403

    def test_a_league_the_user_is_not_in_is_403(self):
        self.client.force_login(self.only_a)
        response = self.switch(REFUSED, league="b")
        assert response.status_code == 403
        assert SESSION_KEY not in self.client.session

    def test_an_unknown_league_is_404(self):
        self.client.force_login(self.la)
        assert self.switch(REFUSED, league="nope").status_code == 404

    def test_a_team_manager_belongs_to_the_team_league(self):
        self.client.force_login(self.tm_z)
        assert self.switch(SWITCHED, league="b").status_code == 303
        assert self.switch(REFUSED, league="a").status_code == 403

    def test_a_system_admin_belongs_to_every_league(self):
        self.client.force_login(self.sa)
        assert self.switch(SWITCHED, league="b").status_code == 303

    def test_the_switch_changes_what_the_permissions_answer_means(self):
        # the cached answer for "no league" is stale after a switch: new body, new ETag
        self.client.force_login(self.la)
        self.client.post(SWITCH, {"league": "a"})
        before = self.client.get(PERMISSIONS)
        self.client.post(SWITCH, {"league": "b"})
        with self.assertNumQueries(4):  # session, user, grants, UNION
            after = self.client.get(PERMISSIONS, HTTP_IF_NONE_MATCH=before["ETag"])
        assert (before.json()["league"], after.status_code) == ("a", 200)
        assert after.json()["league"] == "b"
        assert after["ETag"] != before["ETag"]


class RenderBase(SwitchBase):
    def request(self, user, league=None):
        request = RequestFactory().get("/gamedays/")
        request.user = user
        request.session = {} if league is None else {SESSION_KEY: league.pk}
        return request

    def render(self, template, request, queries):
        # no context processors: only the tags' own queries are counted
        context = {
            "request": request,
            "user": request.user,
            "menu_items": {},
            "csrf_token": get_token(request),
        }
        with self.assertNumQueries(queries):
            # the middleware sets the actor and league the tags read (inert when off)
            return AuthzContextMiddleware(
                lambda r: render_to_string(template, context)
            )(request)

    def set_mode(self, league, area, mode):
        LeagueRollout.objects.update_or_create(
            league=league, area=area, defaults={"mode": mode}
        )


class TestHeaderSwitcher(RenderBase):
    def test_off_renders_no_switcher_and_costs_no_query(self):
        self.set_mode(self.w.a, "gamedays", "on")
        html = self.render(HEADER, self.request(self.la, self.w.a), 1)
        assert "league-switcher" not in html
        assert "switch-league" not in html

    @override_settings(AUTHZ_CONTEXT=True)
    def test_every_area_off_is_hidden_after_one_query(self):
        html = self.render(HEADER, self.request(self.la), 2)  # rollout switches + bell
        assert "league-switcher" not in html

    @override_settings(AUTHZ_CONTEXT=True)
    def test_shadow_everywhere_is_hidden(self):
        # the test weekend: every area *shadow*, nothing visible changes
        for league in (self.w.a, self.w.b):
            self.set_mode(league, "gamedays", "shadow")
        html = self.render(HEADER, self.request(self.la), 2)
        assert "league-switcher" not in html

    @override_settings(AUTHZ_CONTEXT=True)
    def test_one_area_on_shows_the_users_leagues(self):
        self.set_mode(self.w.b, "scoring", "on")
        # rollout, grants, UNION, bell count
        html = self.render(HEADER, self.request(self.la, self.w.a), 4)
        assert 'data-testid="league-switcher"' in html
        assert 'name="league" value="a"' in html
        assert 'name="league" value="b"' in html
        assert 'action="/access/switch-league/"' in html
        assert 'method="post"' in html
        assert "csrfmiddlewaretoken" in html
        assert 'value="/gamedays/"' in html
        assert html.count('aria-current="true"') == 1
        assert "</i>A\n" in html  # the toggle names the active league

    @override_settings(AUTHZ_CONTEXT=True)
    def test_without_an_active_league_the_toggle_invites_a_choice(self):
        self.set_mode(self.w.b, "scoring", "on")
        html = self.render(HEADER, self.request(self.la), 4)
        assert "</i>Liga wählen\n" in html
        assert 'aria-current="true"' not in html

    @override_settings(AUTHZ_CONTEXT=True)
    def test_the_active_league_is_marked_with_a_check(self):
        self.set_mode(self.w.b, "scoring", "on")
        html = self.render(HEADER, self.request(self.la, self.w.a), 4)
        assert html.count("bi-check2") == 1
        assert 'aria-current="true"' in html

    @override_settings(AUTHZ_CONTEXT=True)
    def test_a_request_without_a_user_gets_no_switcher(self):
        # an error page rendered before the authentication middleware ran
        request = self.request(self.la)
        del request.user
        html = render_to_string(HEADER, {"request": request, "menu_items": {}})
        assert "league-switcher" not in html

    @override_settings(AUTHZ_CONTEXT=True)
    def test_one_league_is_hidden(self):
        user = self.only_a
        self.set_mode(self.w.a, "gamedays", "on")
        html = self.render(HEADER, self.request(user), 4)
        assert "league-switcher" not in html

    @override_settings(AUTHZ_CONTEXT=True)
    def test_an_area_on_only_in_a_league_the_user_is_not_in_is_hidden(self):
        user = self.tm_x_la_b
        # a third league, *on*, that the user is not in
        self.set_mode(self.league_c, "gamedays", "on")
        html = self.render(HEADER, self.request(user), 4)
        assert "league-switcher" not in html

    @override_settings(AUTHZ_CONTEXT=True)
    def test_the_anonymous_see_no_switcher_and_cost_no_query(self):
        self.set_mode(self.w.a, "gamedays", "on")
        html = self.render(HEADER, self.request(AnonymousUser()), 0)
        assert "league-switcher" not in html


class TestMemberLeagueSlugs(RenderBase):
    def slugs(self, request, queries):
        from django.template import Context, Template

        template = Template(
            "{% load league_switch %}{% member_league_slugs as slugs %}"
            "{{ slugs|join:',' }}"
        )
        with self.assertNumQueries(queries):
            html = AuthzContextMiddleware(
                lambda r: template.render(Context({"request": r}))
            )(request)
        return set(html.split(",")) if html else set()

    @override_settings(AUTHZ_CONTEXT=False)
    def test_off_returns_empty_without_queries(self):
        assert self.slugs(self.request(self.la, self.w.a), 0) == set()

    @override_settings(AUTHZ_CONTEXT=True)
    def test_anonymous_returns_empty_without_queries(self):
        assert self.slugs(self.request(AnonymousUser()), 0) == set()

    @override_settings(AUTHZ_CONTEXT=True)
    def test_missing_user_returns_empty_without_queries(self):
        request = self.request(self.la)
        del request.user
        assert self.slugs(request, 0) == set()

    @override_settings(AUTHZ_CONTEXT=True)
    def test_member_gets_the_switchable_league_slugs(self):
        assert self.slugs(self.request(self.la, self.w.a), 2) == {"a", "b"}


class TestBootPayload(RenderBase):
    def boot(self, html):
        start = html.index('<script id="ls-league-boot" type="application/json">')
        body = html[start:].split(">", 1)[1].split("</script>", 1)[0]
        return json.loads(body)

    def test_off_is_empty_and_costs_no_query(self):
        html = self.render(BOOT, self.request(self.la, self.w.a), 0)
        assert self.boot(html) == {"league": None, "user": None}

    @override_settings(AUTHZ_CONTEXT=True)
    def test_on_names_the_active_league_and_the_user(self):
        html = self.render(BOOT, self.request(self.la, self.w.b), 1)  # the slug
        assert self.boot(html) == {"league": "b", "user": self.la.pk}

    @override_settings(AUTHZ_CONTEXT=True)
    def test_on_without_an_active_league(self):
        html = self.render(BOOT, self.request(self.la), 0)
        assert self.boot(html) == {"league": None, "user": self.la.pk}

    @override_settings(AUTHZ_CONTEXT=True)
    def test_on_for_the_anonymous(self):
        html = self.render(BOOT, self.request(AnonymousUser()), 0)
        assert self.boot(html) == {"league": None, "user": None}


@override_settings(AUTHZ_CONTEXT=True)
class TestSwitcherReusesTheRequestCache(RenderBase):
    """The header's check reads the rollout rows and grants the request already
    loaded (``modes_for`` and ``grants_for`` are cached on the actor)."""

    PAGE = (
        '{% load access %}{% can "gameday.edit" gd legacy=False as may %}' "{{ may }}"
    )

    def page(self, with_header, queries):
        from django.template import Context, Template

        source = self.PAGE + (
            '{% include "includes/site_header.html" %}' if with_header else ""
        )
        request = self.request(self.la)
        context = Context(
            {
                "request": request,
                "user": self.la,
                "menu_items": {},
                "gd": self.w.gd,
                "csrf_token": get_token(request),
            }
        )
        with self.assertNumQueries(queries):
            return AuthzContextMiddleware(lambda r: Template(source).render(context))(
                request
            )

    def test_a_page_that_decided_pays_nothing_for_the_hidden_switcher(self):
        # the can() through the switch loads the rollout rows; the header reuses them
        assert "league-switcher" not in self.page(False, 1)
        assert "league-switcher" not in self.page(True, 2)

    def test_a_page_that_decided_pays_only_the_union_for_a_shown_switcher(self):
        self.set_mode(self.w.a, "gamedays", "on")
        # with the area on, can() reads rollout and grants; the switcher adds the UNION
        self.page(False, 2)
        assert 'data-testid="league-switcher"' in self.page(True, 4)

    @override_settings(ROOT_URLCONF="access.tests.authz_urls")
    def test_the_error_page_uses_the_requests_actor(self):
        # a refused page renders the header with the actor the view used: its
        # grants are not read again (a second actor would query them twice)
        tm = self.tm_x_la_b
        self.set_mode(self.w.b, "gamedays", "on")
        self.client.force_login(tm)
        # session, gameday, user, grants, the 403 page's menu, rollout, UNION,
        # the implicit single-league membership lookup
        with self.assertNumQueries(8):
            response = self.client.get(f"/pages/gamedays/{self.w.gd.pk}/edit/")
        assert response.status_code == 403
        assert b'data-testid="league-switcher"' in response.content
