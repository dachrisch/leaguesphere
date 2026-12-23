"""Club edit venue map picker and address geocoding endpoint (#3245 follow-up)."""

import re
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from gamedays.models import Club
from gamedays.tests.setup_factories.factories import AssociationFactory
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from teammanager.views import ClubVenueGeocodeView

User = get_user_model()


class ClubVenueMapEditPageTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.association = AssociationFactory(abbr="VMP", name="Venue Map Assoc")
        cls.club = Club.objects.create(
            name="Venue Map Club",
            slug="venue-map-club",
            venue_name="Sportpark",
            venue_street="Stadionallee 5",
            venue_postal_code="86159",
            venue_city="Augsburg",
            venue_country="Deutschland",
            venue_latitude=Decimal("48.371549"),
            venue_longitude=Decimal("10.898451"),
            association=cls.association,
        )
        cls.staff = User.objects.create_user("venue-map-staff", is_staff=True)
        cls.regular = User.objects.create_user("venue-map-regular")

    def setUp(self):
        pin_request_path_caches()
        self.url = reverse("club-edit", kwargs={"slug": self.club.slug})

    # query-assertion-exempt: rendered map markup, not a data outcome
    def test_staff_edit_page_renders_leaflet_map_picker(self):
        self.client.force_login(self.staff)
        response = self.client.get(self.url)
        assert response.status_code == 200
        content = response.content.decode()
        assert 'id="club-venue-map"' in content
        assert "leaflet@1.9.4" in content
        assert "https://unpkg.com/leaflet@1.9.4/dist/leaflet.js" in content
        assert "teammanager/club_venue_map.js" in content
        assert reverse("club-venue-geocode", kwargs={"slug": self.club.slug}) in content
        assert "club-venue-map-labels" in content
        assert 'id="club-venue-map-update"' in content
        assert "Karte aktualisieren" in content or "Update map" in content
        assert "wird nicht geokodiert" not in content
        assert "is not geocoded" not in content


class ClubVenueGeocodeEndpointTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.association = AssociationFactory(abbr="VGE", name="Geocode Assoc")
        cls.club = Club.objects.create(
            name="Geocode Club",
            slug="geocode-club",
            venue_name="Sportpark",
            venue_street="Stadionallee 5",
            venue_postal_code="86159",
            venue_city="Augsburg",
            venue_country="Deutschland",
            association=cls.association,
        )
        cls.staff = User.objects.create_user("geocode-staff", is_staff=True)
        cls.regular = User.objects.create_user("geocode-regular")

    def setUp(self):
        pin_request_path_caches()
        self.url = reverse("club-venue-geocode", kwargs={"slug": self.club.slug})
        self.params = {
            "venue_name": "Sportpark",
            "venue_street": "Stadionallee 5",
            "venue_postal_code": "86159",
            "venue_city": "Augsburg",
            "venue_country": "Deutschland",
        }

    # query-assertion-exempt: anonymous redirect outcome
    def test_anonymous_geocode_request_redirects_to_login(self):
        response = self.client.get(self.url, self.params)
        assert response.status_code == 302
        assert response["Location"].startswith(reverse("login"))

    # query-assertion-exempt: access refusal outcome
    def test_regular_user_is_forbidden(self):
        self.client.force_login(self.regular)
        response = self.client.get(self.url, self.params)
        assert response.status_code == 403

    @patch("teammanager.views.geocode_address")
    def test_staff_geocodes_venue_address_and_returns_coordinates(self, geocode):
        geocode.return_value = (Decimal("48.371549"), Decimal("10.898451"))
        self.client.force_login(self.staff)
        with self.assertNumQueries(4):
            response = self.client.get(self.url, self.params)
        assert response.status_code == 200
        assert response.json() == {
            "found": True,
            "latitude": "48.371549",
            "longitude": "10.898451",
        }
        geocode.assert_called_once_with("Stadionallee 5, 86159 Augsburg, Deutschland")

    @patch("teammanager.views.geocode_address")
    def test_geocode_failure_returns_found_false(self, geocode):
        geocode.return_value = None
        self.client.force_login(self.staff)
        with self.assertNumQueries(4):
            response = self.client.get(self.url, self.params)
        assert response.status_code == 200
        assert response.json() == {"found": False}

    def test_get_can_object_reuses_the_already_loaded_club(self):
        view = ClubVenueGeocodeView()
        view._club = self.club
        view.kwargs = {"slug": self.club.slug}
        with self.assertNumQueries(0):
            assert view.get_can_object() is self.club

    @patch("teammanager.views.geocode_address")
    def test_empty_address_does_not_call_geocoder(self, geocode):
        self.client.force_login(self.staff)
        with self.assertNumQueries(4):
            response = self.client.get(self.url)
        assert response.status_code == 400
        assert response.json() == {"found": False}
        geocode.assert_not_called()


class ClubVenueMapStaticAssetTests(SimpleTestCase):
    def test_picker_script_uses_osm_tiles_draggable_marker_and_geocoder(self):
        path = (
            Path(__file__).resolve().parents[1]
            / "static"
            / "teammanager"
            / "club_venue_map.js"
        )
        source = path.read_text(encoding="utf-8")
        tile_match = re.search(r'L\.tileLayer\(\s*"([^"]+)"', source)
        assert tile_match, "tile layer URL not found"
        tile_url = urlsplit(tile_match.group(1))
        assert tile_url.scheme == "https"
        assert tile_url.hostname == "{s}.tile.openstreetmap.org"
        assert "draggable: true" in source
        assert "dragend" in source
        assert "id_venue_latitude" in source
        assert "id_venue_longitude" in source
        assert "id_venue_coordinate_override" in source
        assert "overrideInput.checked = true" in source
        assert "geocodeEndpoint" in source
        assert "club-venue-map-update" in source
        assert "markerClusterGroup" not in source
