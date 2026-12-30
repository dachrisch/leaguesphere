"""R6-6: "Request access" where an action is refused; the approver badge (R60, R70)."""

from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse

from access.service import requests as service
from access.service.rollout import set_rollout
from access.tests.test_access_requests import RequestTestBase
from core.authz import Actor
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches

HOME = "/help/"  # a plain page with the site header


@override_settings(AUTHZ_CONTEXT=True)
class HeaderTest(RequestTestBase):
    def setUp(self):
        super().setUp()
        cache.clear()  # the badge count is cached per user

    def page(self, user):
        self.client.force_login(user)
        pin_request_path_caches()
        return self.client.get(HOME).content.decode()

    def test_link_for_everyone_badge_for_approvers(self):
        service.file(
            Actor(user=self.target),
            service.target("SCOREKEEPER", team=self.w.x),
        )
        body = self.page(self.target)
        assert 'id="access-nav"' in body and reverse("access-my") in body
        assert 'id="roles-nav"' in body and reverse("access-people") in body
        assert "Rollen beantragen" in body
        assert reverse("requests-inbox") not in body
        body = self.page(self.tm)
        assert reverse("requests-inbox") in body
        assert "Rollen verwalten" in body
        assert "ls-avatar__badge" not in body
        assert 'class="ls-account__count">1<' in body
        # UI review #3146 finding 1: the access links and Logout live in one
        # account menu instead of three separate navbar entries.
        assert 'id="account-nav"' in body
        assert body.index('id="account-nav"') < body.index('id="access-nav"')
        assert body.index('id="access-nav"') < body.index("logout-form")
        # an approver with nothing to decide: the link, no badge
        body = self.page(self.sa)
        assert reverse("requests-inbox") in body and "ls-account__count" not in body

    # query-assertion-exempt: page content only; the header's cost is the cached rollout rows (see test_absent_while_people_is_off)
    def test_absent_for_visitors(self):
        self.client.logout()
        assert "access-nav" not in self.client.get(HOME).content.decode()

    def test_absent_while_people_is_off(self):
        set_rollout(league=self.w.a, area="people", mode="shadow")
        self.client.force_login(self.tm)
        pin_request_path_caches()
        # session, user, the league menu, rollout rows (once, shared by the
        # switcher and this link), grants for the switcher's leagues
        with self.assertNumQueries(5):
            with_flag = self.client.get(HOME)
        assert "access-nav" not in with_flag.content.decode()
        with override_settings(AUTHZ_CONTEXT=False):
            assert "access-nav" not in self.page(self.tm)

    def test_tag_without_request(self):
        from django.template import Context, Template

        with self.assertNumQueries(0):
            out = Template(
                "{% load access_header %}{% access_header as a %}{{ a }}"
            ).render(Context({}))
        assert out == "None"
        from django.contrib.auth.models import AnonymousUser
        from django.template import RequestContext
        from django.test import RequestFactory

        request = RequestFactory().get("/")
        request.user = AnonymousUser()
        with self.assertNumQueries(1):  # a context processor's; none of the tag's
            out = Template(
                "{% load access_header %}{% access_header as a %}{{ a }}"
            ).render(RequestContext(request, {}))
        assert out == "None"


@override_settings(ROOT_URLCONF="access.tests.authz_urls", AUTHZ_CONTEXT=True)
class ForbiddenPageTest(RequestTestBase):
    def test_403_page_offers_the_request(self):
        self.client.force_login(self.tm)
        pin_request_path_caches()
        # session, user, gameday, grants, rollout, the implicit single-league
        # lookup, the 403 page: league menu, the header (cached rollout), its
        # people check, the roster-inbox count checks, inbox, the refused
        # scope's name
        with self.assertNumQueries(12):
            response = self.client.get(f"/pages/gamedays/{self.w.gd.pk}/edit/")
        assert response.status_code == 403
        body = response.content.decode()
        assert 'id="request-access"' in body
        assert f"action=gameday.edit&amp;scope=league%3A{self.w.a.pk}" in body
        # UI review #3146: the page names the missing right and scope instead of
        # accusing the visitor, and points at the request button
        assert "Kein Zugriff" in body
        assert "Unsportliches Verhalten" not in body
        assert "Spieltag bearbeiten und veröffentlichen" in body
        assert self.w.a.name in body

    def test_sentence_names_a_team_and_falls_back_without_one(self):
        from access.templatetags.access_display import refusal_sentence

        team = self.w.x
        with self.assertNumQueries(1):
            text = refusal_sentence(
                {"action": "gameday.edit", "scope": f"team:{team.pk}"}
            )
        assert team.name in text and "Spieltag bearbeiten" in text
        with self.assertNumQueries(0):
            text = refusal_sentence({"action": "nope", "scope": "sys"})
        assert text == "Dir fehlt das Recht „diese Aktion“."
        # a numeric id in a scope that is neither league nor team: no lookup
        with self.assertNumQueries(0):
            text = refusal_sentence({"action": "gameday.edit", "scope": "game:1"})
        assert text == "Dir fehlt das Recht „Spieltag bearbeiten und veröffentlichen“."

    # query-assertion-exempt: page content only; the cost is measured above
    def test_no_offer_while_people_is_off_or_on_a_404(self):
        set_rollout(league=self.w.a, area="people", mode="off")
        self.client.force_login(self.tm)
        response = self.client.get(f"/pages/gamedays/{self.w.gd.pk}/edit/")
        assert response.status_code == 403
        assert "request-access" not in response.content.decode()
        set_rollout(league=self.w.a, area="people", mode="on")
        response = self.client.get("/pages/gamedays/999999/edit/")
        assert response.status_code == 404
        assert "request-access" not in response.content.decode()


@override_settings(AUTHZ_CONTEXT=True)
class BadgeCostTest(RequestTestBase):
    def setUp(self):
        super().setUp()
        cache.clear()

    def test_count_is_computed_once_a_minute(self):
        from access.templatetags.access_header import _count

        set_rollout(league=self.w.b, area="people", mode="on")
        for team in (self.w.z,):
            for name in ("r1", "r2", "r3"):
                from django.contrib.auth.models import User

                user = User.objects.create_user(name)
                service.file(Actor(user=user), service.target("SCOREKEEPER", team=team))
        sa = Actor(user=self.sa)
        assert _count(sa) == 3  # escalated: league B has no admin
        with self.assertNumQueries(0):
            assert _count(Actor(user=self.sa)) == 3
