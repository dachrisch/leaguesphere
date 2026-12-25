"""``admin_add_url``: only a link the user can really open (issue #3423)."""

from unittest.mock import patch

from django.contrib.auth.models import Group, User
from django.contrib.sessions.models import Session
from django.test import RequestFactory, SimpleTestCase

from core.admin_links import admin_add_url


class FakeSite:
    """A site that knows every model and answers with fixed permissions."""

    def __init__(self, name, opens=True, adds=True):
        self.name, self.opens, self.adds = name, opens, adds

    def is_registered(self, model):
        return True

    def has_permission(self, request):
        return self.opens

    def get_model_admin(self, model):
        return self

    def has_add_permission(self, request):
        return self.adds


class TestAdminAddUrl(SimpleTestCase):
    def url(self, *sites, model=Group, **initial):
        request = RequestFactory().get("/")
        with (
            patch("core.admin_links.all_sites", sites),
            patch("core.admin_links.reverse", side_effect=lambda name: f"/{name}/"),
        ):
            return admin_add_url(request, model, **initial)

    def test_the_django_admin_comes_first(self):
        sites = FakeSite("access"), FakeSite("admin")
        self.assertEqual(self.url(*sites), "/admin:auth_group_add/")

    def test_initial_values_become_the_query(self):
        self.assertEqual(
            self.url(FakeSite("admin"), league=3, season=4),
            "/admin:auth_group_add/?league=3&season=4",
        )

    def test_the_league_admins_site_is_the_fallback(self):
        for closed in (
            FakeSite("admin", opens=False),
            FakeSite("admin", adds=False),
        ):
            with self.subTest(opens=closed.opens, adds=closed.adds):
                self.assertEqual(
                    self.url(closed, FakeSite("access")), "/access:auth_group_add/"
                )

    def test_nobody_may_add_means_no_link(self):
        self.assertEqual(self.url(FakeSite("access", adds=False)), "")

    def test_a_model_without_an_admin_has_no_link(self):
        request = RequestFactory().get("/")
        request.user = User(is_staff=True, is_superuser=True, is_active=True)
        self.assertEqual(admin_add_url(request, Session), "")
