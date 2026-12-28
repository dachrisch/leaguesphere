"""The public club index at ``/club/`` (#3471)."""

from http import HTTPStatus

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from access.service.rollout import seed_rows, set_rollout
from core.authz import ON
from gamedays.models import Club
from gamedays.tests.setup_factories.factories import (
    ClubFactory,
    LeagueFactory,
    TeamFactory,
)
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches

URL = "/club/"
# The league menu in the site header, then the directory: clubs and teams, and
# the leagues of the teams when there are any.
MENU_QUERIES = 1
EMPTY_PAGE_QUERIES = MENU_QUERIES + 2
PAGE_QUERIES = MENU_QUERIES + 3


class TestClubIndex(TestCase):
    def setUp(self):
        cache.clear()
        pin_request_path_caches()

    def tearDown(self):
        cache.clear()

    def add_club(self, name):
        club = ClubFactory(name=name)
        TeamFactory(name=f"{name} T", description=f"{name} Team", club=club)
        return club

    def test_anonymous_visitor_gets_every_club_linked_to_its_page(self):
        clubs = [self.add_club("Adler"), self.add_club("Bären")]

        with self.assertNumQueries(PAGE_QUERIES):
            response = self.client.get(URL)

        assert response.status_code == HTTPStatus.OK
        self.assertTemplateUsed(response, "team/all_teams_list.html")
        for club in clubs:
            self.assertContains(response, f'href="/club/{club.slug}/"')
            self.assertContains(response, f"{club.name} Team")

    def test_query_count_is_flat_and_menu_only_once_cached(self):
        for index in range(12):
            self.add_club(f"Club {index}")

        with self.assertNumQueries(PAGE_QUERIES):
            self.client.get(URL)
        with self.assertNumQueries(MENU_QUERIES):
            self.client.get(URL)

    def test_dummy_club_and_teams_are_hidden(self):
        club = self.add_club("Adler")
        dummy = Club.objects.create(name="dummy", slug="dummy")
        TeamFactory(name="Ghost", description="Ghost", location="dummy", club=dummy)
        TeamFactory(name="Ghost2", description="Ghost2", location="dummy", club=club)

        with self.assertNumQueries(PAGE_QUERIES):
            response = self.client.get(URL)

        self.assertContains(response, "Adler")
        self.assertNotContains(response, "/club/dummy/")
        self.assertNotContains(response, "Ghost")

    def test_empty_directory_is_a_page_not_a_404(self):
        with self.assertNumQueries(EMPTY_PAGE_QUERIES):
            response = self.client.get(URL)

        self.assertContains(response, "Keine Vereine vorhanden.")

    def test_page_names_itself_for_visitors_and_search_engines(self):
        with self.assertNumQueries(EMPTY_PAGE_QUERIES):
            response = self.client.get(URL)

        self.assertContains(response, "<title>LeagueSphere - Vereine</title>")
        self.assertContains(response, '<meta name="description" content="Alle Vereine')

    @override_settings(AUTHZ_CONTEXT=True)
    # query-assertion-exempt: access outcome; the page budget is pinned above
    def test_page_stays_open_where_the_roster_picker_is_gated(self):
        league = LeagueFactory()
        seed_rows()
        set_rollout(league="all", area="rosters", mode=ON)
        self.client.force_login(User.objects.create_user("no-grant"))
        session = self.client.session
        session["active_league"] = league.pk
        session.save()

        # the picker is decided on roster.read, which is why /club/ is no redirect
        picker = self.client.get(reverse("roster-list-for-all-teams"))
        assert picker.status_code == HTTPStatus.FORBIDDEN
        assert self.client.get(URL).status_code == HTTPStatus.OK

    def test_page_is_read_only(self):
        with self.assertNumQueries(0):
            response = self.client.post(URL)

        assert response.status_code == HTTPStatus.METHOD_NOT_ALLOWED

    # query-assertion-exempt: routing outcome; the club page budget is pinned in test_club_detail
    def test_neighbouring_club_routes_are_unchanged(self):
        club = self.add_club("Adler")

        assert reverse("club-list") == URL
        assert self.client.get("/club").status_code == HTTPStatus.MOVED_PERMANENTLY
        assert self.client.get(f"/club/{club.slug}/").status_code == HTTPStatus.OK
        assert self.client.get("/club/nope/").status_code == HTTPStatus.NOT_FOUND
