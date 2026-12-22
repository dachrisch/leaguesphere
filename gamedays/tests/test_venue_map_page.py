"""Public server-rendered venue map page (#3245)."""

import re
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlsplit

from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from gamedays.models import Association, Club, Gameday, TeamCategory
from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    LeagueFactory,
    SeasonFactory,
    TeamFactory,
)
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from roster.tests.setup_factories.factories_roster import PlayerlistFactory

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

    def test_anonymous_page_renders_leaflet_map_filters_and_coverage(self):
        with self.assertNumQueries(PAGE_QUERIES):
            response = self.client.get(URL)
        assert response.status_code == 200
        content = response.content.decode()
        assert "leaflet@1.9.4" in content
        assert "leaflet.markercluster@1.5.3" in content
        assert "https://www.openstreetmap.org/copyright" in content
        assert 'id="venue-map"' in content
        assert "Liga Karte" in content
        assert "2026" in content
        assert "Bayern" in content
        assert "Herren" in content
        assert "Map Club" in content
        assert "Partial Map Club" in content
        assert "No Venue Map Club" in content
        assert reverse("api-venue-map") in content
        assert "venues/venue_map.js" in content
        assert "Missing coordinates" in content or "Koordinaten fehlen" in content
        assert "Missing venue" in content or "Spielort fehlt" in content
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
    def test_map_script_uses_osm_tiles_and_marker_cluster(self):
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
        assert "markerClusterGroup" in source
