"""Access pages in English (i18n) and the /access/ redirect."""

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from access.models import SYSTEM, Grant
from access.service import requests as request_service
from access.service.rollout import set_rollout
from access.tests.world import World
from core.authz import Actor


@override_settings(AUTHZ_CONTEXT=True)
class AccessPagesEnglishTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()
        cls.sa = User.objects.create_user("sa")
        Grant.objects.grant(cls.sa, preset="SYSTEM_ADMIN", by=SYSTEM)
        cls.tm = User.objects.create_user("tm")
        Grant.objects.grant(cls.tm, preset="TEAM_MANAGER", team=cls.w.x, by=SYSTEM)
        cls.target = User.objects.create_user("target", email="t@example.org")
        cls.la = User.objects.create_user("la")
        Grant.objects.grant(cls.la, preset="LEAGUE_ADMIN", league=cls.w.a, by=SYSTEM)

    def setUp(self):
        set_rollout(league=self.w.a, area="people", mode="on")

    def get(self, user, url, **kwargs):
        self.client.force_login(user)
        return self.client.get(url, HTTP_ACCEPT_LANGUAGE="en", **kwargs)

    # query-assertion-exempt: translated bytes only; page costs are pinned in the access page tests
    def test_my_access_is_english(self):
        body = self.get(self.target, reverse("access-my")).content.decode()
        assert "My access" in body and "Mein Zugang" not in body
        assert "Rolle beantragen" not in body

    # query-assertion-exempt: translated bytes only
    def test_inbox_is_english(self):
        request_service.file(
            Actor(user=self.target),
            request_service.target("SCOREKEEPER", team=self.w.x),
        )
        body = self.get(self.tm, reverse("requests-inbox")).content.decode()
        assert "Requests" in body and "Approve" in body and "Deny" in body
        assert "Access requests" in body and "Zugriffsanfragen" not in body
        assert "Open player transfers" in body and "Open player changes" in body
        assert "Open requests you can edit or decide." in body
        assert "Zustimmen" not in body and "Ablehnen" not in body

    # query-assertion-exempt: translated bytes only
    def test_people_index_is_english(self):
        body = self.get(self.sa, reverse("access-people")).content.decode()
        assert "Role management" in body
        assert "Search league, team or person" in body
        assert "Request a right" not in body
        assert 'id="request-form"' not in body
        assert "Rollen-Verwaltung" not in body
        # a non-manager is refused and gets no request form
        plain = self.get(self.target, reverse("access-people"))
        assert plain.status_code == 403
        assert 'id="request-form"' not in plain.content.decode()

    # query-assertion-exempt: translated bytes only
    def test_user_profile_page_is_english(self):
        body = self.get(
            self.sa, reverse("access-roles-user", kwargs={"pk": self.target.pk})
        ).content.decode()
        assert "Roles of" in body and "Grant role" in body and "Area type" in body
        assert "Rollen von" not in body and "Rolle vergeben" not in body

    # query-assertion-exempt: translated bytes only
    def test_league_and_platform_and_audit_pages_are_english(self):
        league = self.get(
            self.sa, reverse("access-roles-league", kwargs={"pk": self.w.a.pk})
        ).content.decode()
        assert "Grant role" in league and "Teams of the current season" in league
        assert "Rolle vergeben" not in league
        platform = self.get(self.sa, reverse("access-roles-platform")).content.decode()
        assert "Platform roles" in platform and "Plattform-Rollen" not in platform
        audit = self.get(
            self.sa, reverse("access-audit-league", kwargs={"pk": self.w.a.pk})
        ).content.decode()
        assert "Audit log" in audit and "Roles and join links" in audit
        assert "Protokoll" not in audit

    # query-assertion-exempt: translated bytes only
    def test_user_profile_scope_picker_and_optgroup_are_english(self):
        Grant.objects.grant(self.target, preset="SCOREKEEPER", team=self.w.x, by=SYSTEM)
        url = reverse("access-roles-user", kwargs={"pk": self.target.pk})
        body = self.get(
            self.la,
            url + f"?grant_type=team&grant_scope=team:{self.w.x.pk}",
        ).content.decode()
        assert "Advanced: a single right" in body
        assert "Search area" in body
        assert "Search and choose an area." in body
        assert "Erweitert: ein einzelnes Recht" not in body

    # query-assertion-exempt: translated bytes only
    def test_join_and_invite_shells_are_english(self):
        self.client.logout()
        join = self.client.get("/access/join/", HTTP_ACCEPT_LANGUAGE="en")
        assert join.status_code == 200
        assert "Join team" in join.content.decode()
        assert "Team beitreten" not in join.content.decode()
        invite = self.client.get("/access/invite/", HTTP_ACCEPT_LANGUAGE="en")
        assert invite.status_code == 200
        assert "Invitation" in invite.content.decode()

    # query-assertion-exempt: translated bytes only
    def test_german_remains_the_default(self):
        self.client.force_login(self.target)
        body = self.client.get(reverse("access-my")).content.decode()
        assert "Mein Zugang" in body


class AccessIndexRedirectTest(TestCase):
    # query-assertion-exempt: redirect target only
    def test_anonymous_goes_to_login_for_my_access(self):
        response = self.client.get("/access/")
        assert response.status_code == 302
        assert "/login/" in response["Location"]
        assert "next=/access/my/" in response["Location"]

    # query-assertion-exempt: redirect target only
    def test_signed_in_goes_to_my_access(self):
        user = User.objects.create_user("plain")
        self.client.force_login(user)
        response = self.client.get("/access/")
        assert response.status_code == 302
        assert response["Location"] == reverse("access-my")
