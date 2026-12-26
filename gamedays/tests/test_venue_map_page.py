"""Public server-rendered venue map page (#3245)."""

import re
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from access.models import SYSTEM, Grant
from gamedays.models import Association, Club, Gameday, TeamCategory
from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    LeagueFactory,
    SeasonFactory,
    TeamFactory,
)
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from roster.tests.setup_factories.factories_roster import PlayerlistFactory

User = get_user_model()

URL = "/venues/map/"
PAGE_QUERIES = 9


class VenueMapPageTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.today = timezone.now().date()
        cls.association = Association.objects.create(abbr="BHV", name="Bayern")
        cls.league = LeagueFactory(name="Liga Karte", slug="liga-karte")
        cls.season = SeasonFactory(name="2026", slug="2026")
        cls.club = Club.objects.create(
            name="Map Club",
            slug="map-club",
            display_name="Map Brand",
            association=cls.association,
            venue_name="Map Park",
            venue_street="Map Street 1",
            venue_postal_code="86159",
            venue_city="Augsburg",
            venue_country="Deutschland",
            venue_latitude=Decimal("48.371549"),
            venue_longitude=Decimal("10.898451"),
        )
        cls.partial_club = Club.objects.create(
            name="Partial Map Club",
            slug="partial-map-club",
            association=cls.association,
            venue_name="Partial Park",
            venue_street="Partial Street 2",
            venue_city="Augsburg",
        )
        cls.no_venue_club = Club.objects.create(
            name="No Venue Map Club",
            slug="no-venue-map-club",
            association=cls.association,
        )
        cls.team = TeamFactory(
            name="Map Herren",
            description="Map Herren",
            club=cls.club,
            category=TeamCategory.ADULTS,
        )
        cls.gameday = GamedayFactory(
            season=cls.season,
            league=cls.league,
            date=cls.today + timedelta(days=2),
            name="Map Next",
            venue=cls.club,
            status=Gameday.STATUS_PUBLISHED,
        )
        PlayerlistFactory(
            team=cls.team,
            season=cls.season,
            jersey_number=7,
            player__person__first_name="Hidden",
            player__person__last_name="Player",
            player__pass_number=1234567,
        )

    def setUp(self):
        pin_request_path_caches()

    def test_head_carries_meta_description_and_title_without_stray_text(self):
        with self.assertNumQueries(PAGE_QUERIES):
            html = self.client.get(URL, HTTP_ACCEPT_LANGUAGE="de").content.decode()

        description = (
            "Alle Vereins-Spielorte auf OpenStreetMap, filterbar nach Liga und Saison."
        )
        head, body = html.split("</head>", 1)
        assert f'<meta name="description" content="{description}">' in head
        assert "<title>LeagueSphere - Spielort-Karte</title>" in head
        assert description not in body
        assert html.count(description) == 1

    def test_anonymous_page_renders_leaflet_map_filters_and_intro_link(self):
        with self.assertNumQueries(PAGE_QUERIES):
            response = self.client.get(URL)
        assert response.status_code == 200
        content = response.content.decode()
        assert "leaflet@1.9.4" in content
        assert "leaflet.markercluster@1.5.3" not in content
        assert "https://www.openstreetmap.org/copyright" in content
        assert 'href="https://www.openstreetmap.org/"' in content
        assert 'target="_blank"' in content
        assert 'rel="noopener"' in content
        assert 'id="venue-map"' in content
        assert "Liga Karte" in content
        assert "2026" in content
        assert "Bayern" in content
        assert "Erwachsene" in content
        assert reverse("api-venue-map") in content
        assert "venues/venue_map.js?v=4" in content
        assert 'data-color-mode="league"' in content
        assert 'data-color-mode="association"' in content
        assert 'id="venue-map-legend"' in content
        assert "Liga" in content
        assert "Landesverband" in content
        assert "League" in content or "Liga" in content
        assert "Association" in content or "Landesverband" in content
        payload = response.context["initial_payload"]
        assert [row["club"]["slug"] for row in payload["markers"]] == ["map-club"]
        assert payload["markers"][0]["club"]["url"] == reverse(
            "club-detail", kwargs={"slug": "map-club"}
        )
        assert payload["markers"][0]["next_gameday"]["name"] == "Map Next"
        assert {row["club"]["slug"] for row in payload["coverage"]} == {
            "partial-map-club",
            "no-venue-map-club",
        }
        assert response.context["filter_options"]["leagues"][0]["name"] == "Liga Karte"
        assert "venue_heading" not in response.context["ui_labels"]
        assert "open_in_osm" not in response.context["ui_labels"]

    def test_anonymous_page_does_not_render_coverage_section(self):
        with self.assertNumQueries(PAGE_QUERIES):
            response = self.client.get(URL)
        content = response.content.decode()
        assert "Map Club" not in content
        assert "Partial Map Club" not in content
        assert "No Venue Map Club" not in content
        assert 'id="venue-coverage"' not in content
        assert "Missing venues and coordinates" not in content
        assert "Fehlende Spielorte und Koordinaten" not in content

    def test_staff_sees_coverage_section_with_club_edit_links(self):
        staff = User.objects.create_user("venue-page-staff", is_staff=True)
        self.client.force_login(staff)
        with self.assertNumQueries(PAGE_QUERIES + 2):
            response = self.client.get(URL)
        content = response.content.decode()
        assert 'id="venue-coverage"' in content
        assert "Partial Map Club" in content
        assert "No Venue Map Club" in content
        assert reverse("club-edit", kwargs={"slug": "partial-map-club"}) in content
        assert reverse("club-edit", kwargs={"slug": "no-venue-map-club"}) in content
        assert (
            f'href="{reverse("club-detail", kwargs={"slug": "partial-map-club"})}"'
            not in content
        )
        assert (
            f'href="{reverse("club-edit", kwargs={"slug": "partial-map-club"})}"'
            in content
        )
        assert "Missing coordinates" in content or "Koordinaten fehlen" in content
        assert "Missing venue" in content or "Spielort fehlt" in content

    def test_league_admin_sees_coverage_section_with_club_edit_links(self):
        league_admin = User.objects.create_user("venue-page-league-admin")
        Grant.objects.grant(
            league_admin, preset="LEAGUE_ADMIN", league=self.league, by=SYSTEM
        )
        self.client.force_login(league_admin)
        with self.assertNumQueries(PAGE_QUERIES + 3):
            response = self.client.get(URL)
        content = response.content.decode()
        assert 'id="venue-coverage"' in content
        assert reverse("club-edit", kwargs={"slug": "partial-map-club"}) in content

    def test_regular_user_does_not_see_coverage_section(self):
        regular = User.objects.create_user("venue-page-regular")
        self.client.force_login(regular)
        with self.assertNumQueries(PAGE_QUERIES + 3):
            response = self.client.get(URL)
        content = response.content.decode()
        assert 'id="venue-coverage"' not in content
        assert "Partial Map Club" not in content

    @patch("gamedays.venue_map.policy_registered", return_value=False)
    def test_non_staff_user_without_policy_registry_does_not_see_coverage(
        self, _policy_registered
    ):
        regular = User.objects.create_user("venue-page-no-policy")
        self.client.force_login(regular)
        with self.assertNumQueries(PAGE_QUERIES + 2):
            response = self.client.get(URL)
        content = response.content.decode()
        assert 'id="venue-coverage"' not in content
        assert "Partial Map Club" not in content

    def test_club_manager_does_not_see_coverage_section(self):
        manager = User.objects.create_user("venue-page-manager")
        Grant.objects.grant(
            manager, preset="CLUB_MANAGER", club=self.partial_club, by=SYSTEM
        )
        self.client.force_login(manager)
        with self.assertNumQueries(PAGE_QUERIES + 3):
            response = self.client.get(URL)
        content = response.content.decode()
        assert 'id="venue-coverage"' not in content
        assert "Partial Map Club" not in content

    def test_page_does_not_expose_private_player_data(self):
        with self.assertNumQueries(PAGE_QUERIES):
            response = self.client.get(URL)
        content = response.content.decode()
        assert "Hidden" not in content
        assert "1234567" not in content
        assert "jersey" not in content

    def test_page_is_public_and_rejects_post(self):
        with self.assertNumQueries(PAGE_QUERIES):
            get_response = self.client.get(URL)
        assert get_response.status_code == 200
        with self.assertNumQueries(0):
            post_response = self.client.post(URL)
        assert post_response.status_code == 405

    def test_query_count_does_not_grow_with_more_clubs_and_teams(self):
        with self.assertNumQueries(PAGE_QUERIES):
            self.client.get(URL)
        for index in range(5):
            club = Club.objects.create(
                name=f"Page Extra Club {index}",
                slug=f"page-extra-club-{index}",
                venue_name=f"Page Extra Park {index}",
                venue_latitude=Decimal("50.000000"),
                venue_longitude=Decimal("9.000000"),
            )
            TeamFactory(
                name=f"Page Extra Team {index}",
                description=f"Page Extra Team {index}",
                club=club,
                category=TeamCategory.YOUTH_U13,
            )
        with self.assertNumQueries(PAGE_QUERIES):
            response = self.client.get(URL)
        assert len(response.context["initial_payload"]["markers"]) == 6


class VenueMapStaticAssetTests(SimpleTestCase):
    def test_map_script_uses_osm_tiles_without_marker_clustering(self):
        path = (
            Path(__file__).resolve().parents[1] / "static" / "venues" / "venue_map.js"
        )
        source = path.read_text(encoding="utf-8")
        match = re.search(r'L\.tileLayer\(\s*"([^"]+)"', source)
        assert match, "tile layer URL not found"
        tile_url = urlsplit(match.group(1))
        assert tile_url.scheme == "https"
        assert tile_url.hostname == "{s}.tile.openstreetmap.org"
        assert tile_url.path == "/{z}/{x}/{y}.png"
        assert "openstreetmap.org/copyright" in source
        assert "markerClusterGroup" not in source
        assert "L.layerGroup()" in source
        assert "venue-osm-card" not in source
        assert "openstreetmap.org/?mlat=" not in source
        assert "CATEGORY_PALETTE" in source
        assert "buildColorMap" in source
        assert "id * 137.508" not in source
        assert "club_edit_url_template" in source
        assert "venue-map-legend" in source
        assert "data-color-mode" in source
        assert "syncColorModeFromSelects" in source
        assert "marker.leagues" in source
