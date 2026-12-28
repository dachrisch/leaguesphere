"""
Tests for LeagueSphere sitemap functionality.

Following TDD principles - these tests define the expected behavior
before implementation.
"""

from datetime import timedelta

import pytest
from django.contrib.sites.models import Site
from django.test import TestCase, Client
from django.utils import timezone

from gamedays.models import Gameday, Season, League, Team
from league_table.tests.setup_factories.factories_leaguetable import (
    LeagueSeasonConfigFactory,
)
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from league_manager.sitemaps import (
    StaticViewSitemap,
    LeaguetableSitemap,
    GamedaySitemap,
    PasscheckTeamSitemap,
    OfficialsSitemap,
)


class TestStaticViewSitemap(TestCase):
    """Test static pages are included in sitemap."""

    def setUp(self):
        self.sitemap = StaticViewSitemap()

    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_static_sitemap_returns_home_page(self):
        """Test home page is in static sitemap."""
        items = list(self.sitemap.items())
        assert "/" in items

    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_static_sitemap_returns_liveticker_page(self):
        """Test liveticker page is in static sitemap."""
        items = list(self.sitemap.items())
        assert "/liveticker/v2/" in items

    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_static_sitemap_lists_no_scorecard(self):
        """The scorecard is behind the login, so crawlers get no link to it."""
        items = list(self.sitemap.items())
        assert not [item for item in items if item.startswith("/scorecard/")]

    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_static_sitemap_returns_venue_map_page(self):
        """Test the public venue map is in the static sitemap."""
        items = list(self.sitemap.items())
        assert "/venues/map/" in items

    # query-assertion-exempt: the static sitemap is a constant list, no query
    def test_static_sitemap_returns_club_index_page(self):
        """Test the public club index is in the static sitemap."""
        assert "/club/" in self.sitemap.items()

    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_static_sitemap_home_has_highest_priority(self):
        """Test home page has priority 1.0."""
        priority = self.sitemap.priority("/")
        assert priority == 1.0

    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_static_sitemap_other_pages_have_lower_priority(self):
        """Test other static pages have priority 0.8."""
        priority = self.sitemap.priority("/liveticker/v2/")
        assert priority == 0.8

    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_static_sitemap_has_daily_changefreq(self):
        """Test static pages have daily change frequency."""
        # changefreq is a class attribute in Django sitemaps
        assert self.sitemap.changefreq == "daily"


class TestLeaguetableSitemap(TestCase):
    """Test league table pages are included in sitemap."""

    def setUp(self):
        self.sitemap = LeaguetableSitemap()
        # Create test data
        self.season = Season.objects.create(name="2025")
        self.league = League.objects.create(name="Liga A")

    def test_leaguetable_sitemap_lists_only_configured_tables(self):
        """The slugs of the leagues and seasons that have a table."""
        season = Season.objects.create(name="2025/2026", slug="2025-2026")
        LeagueSeasonConfigFactory(league=self.league, season=season)
        with self.assertNumQueries(1):
            items = list(self.sitemap.items())
        assert items == [f"/leaguetable/{self.league.slug}/2025-2026/"]
        pin_request_path_caches()
        with self.assertNumQueries(10):
            response = self.client.get(items[0])
        assert response.status_code == 200
        assert response.context["current_season"] == "2025/2026"

    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_leaguetable_sitemap_has_correct_priority(self):
        """Test league table pages have priority 0.8."""
        # priority is a class attribute in Django sitemaps
        assert self.sitemap.priority == 0.8

    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_leaguetable_sitemap_has_weekly_changefreq(self):
        """Test league table pages change weekly."""
        # changefreq is a class attribute in Django sitemaps
        assert self.sitemap.changefreq == "weekly"


@pytest.mark.django_db
class TestGamedaySitemap(TestCase):
    """Test gameday detail pages are included in sitemap."""

    def setUp(self):
        from django.contrib.auth.models import User

        self.sitemap = GamedaySitemap()
        self.season = Season.objects.create(name="2025")
        self.league = League.objects.create(name="Liga A")
        # Create a user for the gameday author foreign key
        self.user = User.objects.create_user(username="testuser", password="testpass")

    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_gameday_sitemap_returns_public_gamedays(self):
        """Test only public gameday detail pages are in sitemap."""
        # Create a gameday
        gameday = Gameday.objects.create(
            name="Spieltag 1",
            season=self.season,
            league=self.league,
            date=timezone.now().date(),
            start=timezone.now().time(),
            author=self.user,
        )

        items = list(self.sitemap.items())
        assert gameday in items

    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_gameday_sitemap_excludes_future_gamedays(self):
        """Test future gamedays are excluded from sitemap."""
        # Create a future gameday (more than 7 days ahead)
        future_date = timezone.now().date() + timedelta(days=10)
        future_gameday = Gameday.objects.create(
            name="Future Spieltag",
            season=self.season,
            league=self.league,
            date=future_date,
            start=timezone.now().time(),
            author=self.user,
        )

        items = list(self.sitemap.items())
        # Future gamedays should not be in sitemap
        assert future_gameday not in items

    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_gameday_sitemap_location_is_detail_url(self):
        """Test gameday sitemap returns correct detail URL."""
        gameday = Gameday.objects.create(
            name="Spieltag 1",
            season=self.season,
            league=self.league,
            date=timezone.now().date(),
            start=timezone.now().time(),
            author=self.user,
        )

        location = self.sitemap.location(gameday)
        expected_url = f"/gamedays/gameday/{gameday.pk}/"
        assert location == expected_url

    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_gameday_sitemap_has_correct_priority(self):
        """Test gameday pages have priority 0.7."""
        # priority is a class attribute in Django sitemaps
        assert self.sitemap.priority == 0.7

    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_gameday_sitemap_has_weekly_changefreq(self):
        """Test gameday pages change weekly."""
        # changefreq is a class attribute in Django sitemaps
        assert self.sitemap.changefreq == "weekly"


@pytest.mark.django_db
class TestPasscheckTeamSitemap(TestCase):
    """Test passcheck team roster pages are included in sitemap."""

    def setUp(self):
        self.sitemap = PasscheckTeamSitemap()

    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_passcheck_sitemap_returns_teams(self):
        """Test team roster pages are in sitemap."""
        team = Team.objects.create(
            name="Test Team", description="Test Description", location="Test City"
        )

        items = list(self.sitemap.items())
        assert team in items

    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_passcheck_sitemap_location_is_roster_url(self):
        """Test passcheck sitemap returns correct roster URL."""
        team = Team.objects.create(
            name="Test Team", description="Test Description", location="Test City"
        )

        location = self.sitemap.location(team)
        expected_url = f"/club/{team.club.slug}/team/{team.pk}/list/"
        assert location == expected_url

    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_passcheck_sitemap_has_correct_priority(self):
        """Test team pages have priority 0.6."""
        # priority is a class attribute in Django sitemaps
        assert self.sitemap.priority == 0.6

    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_passcheck_sitemap_has_weekly_changefreq(self):
        """Test team pages change weekly."""
        # changefreq is a class attribute in Django sitemaps
        assert self.sitemap.changefreq == "weekly"


@pytest.mark.django_db
class TestOfficialsSitemap(TestCase):
    """Test officials pages are included in sitemap."""

    def setUp(self):
        self.sitemap = OfficialsSitemap()

    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_officials_sitemap_returns_static_pages(self):
        """Test officials static pages are in sitemap."""
        items = list(self.sitemap.items())
        assert "/officials/einsaetze/" in items

    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_officials_sitemap_has_correct_priority(self):
        """Test officials pages have priority 0.5."""
        # priority is a class attribute in Django sitemaps
        assert self.sitemap.priority == 0.5

    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_officials_sitemap_has_weekly_changefreq(self):
        """Test officials pages change weekly."""
        # changefreq is a class attribute in Django sitemaps
        assert self.sitemap.changefreq == "weekly"


class TestSitemapXMLEndpoint(TestCase):
    """Test sitemap.xml endpoint returns valid XML."""

    def setUp(self):
        self.client = Client()
        # Ensure site exists for sitemap framework
        Site.objects.get_or_create(
            pk=1,
            defaults={"domain": "example.com", "name": "example.com"},
        )

    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_sitemap_xml_is_accessible(self):
        response = self.client.get("/sitemap.xml")
        self.assertEqual(response.status_code, 200)

    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_sitemap_xml_returns_xml_content_type(self):
        response = self.client.get("/sitemap.xml")
        self.assertIn("xml", response["Content-Type"])

    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_sitemap_xml_contains_urlset_tag(self):
        response = self.client.get("/sitemap.xml")
        self.assertContains(response, "<urlset")

    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_sitemap_xml_contains_valid_namespace(self):
        response = self.client.get("/sitemap.xml")
        self.assertContains(
            response, 'xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"'
        )

    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_sitemap_xml_contains_home_page(self):
        from django.conf import settings

        response = self.client.get("/sitemap.xml")
        expected_domain = settings.SITEMAP_DOMAIN
        self.assertContains(response, f"<loc>https://{expected_domain}/</loc>")

    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_sitemap_xml_contains_priority(self):
        response = self.client.get("/sitemap.xml")
        self.assertContains(response, "<priority>")

    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_sitemap_xml_contains_changefreq(self):
        response = self.client.get("/sitemap.xml")
        self.assertContains(response, "<changefreq>")


class TestRobotsTxtEndpoint(TestCase):
    """Test robots.txt endpoint returns correct content."""

    def setUp(self):
        self.client = Client()

    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_robots_txt_is_accessible(self):
        response = self.client.get("/robots.txt")
        self.assertEqual(response.status_code, 200)

    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_robots_txt_returns_text_content_type(self):
        response = self.client.get("/robots.txt")
        self.assertEqual(response["Content-Type"], "text/plain")

    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_robots_txt_contains_user_agent(self):
        response = self.client.get("/robots.txt")
        self.assertContains(response, "User-agent: *")

    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_robots_txt_contains_sitemap_location_directive(self):
        response = self.client.get("/robots.txt")
        self.assertContains(response, "Sitemap:")

    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_robots_txt_contains_sitemap_filename(self):
        response = self.client.get("/robots.txt")
        self.assertContains(response, "sitemap.xml")

    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_robots_txt_disallows_create(self):
        response = self.client.get("/robots.txt")
        self.assertContains(response, "Disallow: /*/create/")

    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_robots_txt_disallows_update(self):
        response = self.client.get("/robots.txt")
        self.assertContains(response, "Disallow: /*/update/")

    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_robots_txt_disallows_delete(self):
        response = self.client.get("/robots.txt")
        self.assertContains(response, "Disallow: /*/delete/")

    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_robots_txt_allows_leaguetable(self):
        response = self.client.get("/robots.txt")
        self.assertContains(response, "Allow: /leaguetable/")

    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_robots_txt_allows_liveticker(self):
        response = self.client.get("/robots.txt")
        self.assertContains(response, "Allow: /liveticker/")

    # query-assertion-exempt: pre-existing test; R2 moved its fixture import to roster
    def test_robots_txt_does_not_advertise_the_scorecard(self):
        response = self.client.get("/robots.txt")
        self.assertNotContains(response, "/scorecard/")
