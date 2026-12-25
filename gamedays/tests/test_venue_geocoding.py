"""Venue address helpers and Nominatim geocoding (#3245).

All HTTP is mocked: the suite never reaches the network. Geocoding is disabled
globally by the root conftest and enabled only inside the tests that need it.
"""

from decimal import Decimal
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase, TestCase, override_settings
from django.core.exceptions import ValidationError

from gamedays.models import Club
from gamedays.service.venue import (
    venue_address_lines,
    venue_address_text,
    venue_geocode_query,
)


class VenueAddressHelperTests(SimpleTestCase):
    def test_address_lines_skip_empty_parts(self):
        club = Club(
            name="Empty",
            venue_name="Sportpark",
            venue_street="",
            venue_postal_code="",
            venue_city="Augsburg",
            venue_country="",
        )
        assert venue_address_lines(club) == ["Sportpark", "Augsburg"]
        assert venue_address_text(club) == "Sportpark, Augsburg"

    def test_address_lines_keep_all_parts_in_order(self):
        club = Club(
            name="Full",
            venue_name="Sportpark Süd",
            venue_street="Stadionallee 5",
            venue_postal_code="86159",
            venue_city="Augsburg",
            venue_country="Deutschland",
        )
        assert venue_address_lines(club) == [
            "Sportpark Süd",
            "Stadionallee 5",
            "86159 Augsburg",
            "Deutschland",
        ]
        assert venue_address_text(club) == (
            "Sportpark Süd, Stadionallee 5, 86159 Augsburg, Deutschland"
        )

    def test_geocode_query_prefers_street_and_falls_back_to_venue_name(self):
        street = Club(
            name="Street",
            venue_name="Sportpark",
            venue_street="Stadionallee 5",
            venue_postal_code="86159",
            venue_city="Augsburg",
            venue_country="Deutschland",
        )
        assert venue_geocode_query(street) == (
            "Stadionallee 5, 86159 Augsburg, Deutschland"
        )

        name = Club(
            name="Name",
            venue_name="Waldstadion",
            venue_city="Augsburg",
            venue_country="Deutschland",
        )
        assert venue_geocode_query(name) == "Waldstadion, Augsburg, Deutschland"

    def test_geocode_query_is_empty_without_venue_fields(self):
        assert venue_geocode_query(Club(name="None")) == ""


class GeocodeAddressTests(SimpleTestCase):
    def setUp(self):
        self.settings_override = override_settings(
            VENUE_GEOCODING_ENABLED=True,
            VENUE_GEOCODING_USER_AGENT="LeagueSphere test agent",
            VENUE_GEOCODING_TIMEOUT_SECONDS=3,
        )
        self.settings_override.enable()
        self.addCleanup(self.settings_override.disable)
        self.cache = MagicMock()
        self.cache.add.return_value = True
        self.cache.get.return_value = None
        self.patchers = [
            patch(
                "gamedays.service.venue_geocoding.cache",
                self.cache,
            ),
            patch("gamedays.service.venue_geocoding.time.sleep"),
        ]
        for patcher in self.patchers:
            patcher.start()
            self.addCleanup(patcher.stop)

    def _response(self, status_code=200, payload=None):
        response = MagicMock()
        response.status_code = status_code
        if isinstance(payload, Exception):
            response.json.side_effect = payload
        else:
            response.json.return_value = payload
        return response

    @patch("gamedays.service.venue_geocoding.requests.get")
    def test_success_sends_user_agent_and_returns_coordinates(self, get):
        get.return_value = self._response(
            payload=[{"lat": "48.371549", "lon": "10.898451"}]
        )

        from gamedays.service.venue_geocoding import geocode_address

        result = geocode_address("Stadionallee 5, 86159 Augsburg, Deutschland")

        assert result == (Decimal("48.371549"), Decimal("10.898451"))
        get.assert_called_once()
        _, kwargs = get.call_args
        assert kwargs["headers"]["User-Agent"] == "LeagueSphere test agent"
        assert kwargs["params"]["q"] == "Stadionallee 5, 86159 Augsburg, Deutschland"
        assert kwargs["params"]["format"] == "jsonv2"
        assert kwargs["timeout"] == 3

    @override_settings(VENUE_GEOCODING_ENABLED=False)
    @patch("gamedays.service.venue_geocoding.requests.get")
    def test_disabled_geocoding_does_not_call_http(self, get):
        from gamedays.service.venue_geocoding import geocode_address

        assert geocode_address("Somewhere") is None
        get.assert_not_called()

    @patch("gamedays.service.venue_geocoding.requests.get")
    def test_empty_query_does_not_call_http(self, get):
        from gamedays.service.venue_geocoding import geocode_address

        assert geocode_address("") is None
        get.assert_not_called()

    @patch("gamedays.service.venue_geocoding.requests.get")
    def test_recent_request_sleeps_before_the_next_call(self, get):
        self.cache.get.return_value = 100.0
        get.return_value = self._response(payload=[{"lat": "1", "lon": "2"}])
        with (
            patch(
                "gamedays.service.venue_geocoding.time.monotonic",
                side_effect=[100.25, 100.25, 101.25],
            ),
            patch("gamedays.service.venue_geocoding.time.sleep") as sleep,
        ):
            from gamedays.service.venue_geocoding import geocode_address

            assert geocode_address("Somewhere") == (
                Decimal("1.000000"),
                Decimal("2.000000"),
            )
        sleep.assert_called_once_with(0.75)

    @patch("gamedays.service.venue_geocoding.requests.get")
    def test_request_outside_the_interval_does_not_sleep(self, get):
        self.cache.get.return_value = 100.0
        get.return_value = self._response(payload=[{"lat": "1", "lon": "2"}])
        with (
            patch(
                "gamedays.service.venue_geocoding.time.monotonic",
                side_effect=[100.0, 102.0, 102.0],
            ),
            patch("gamedays.service.venue_geocoding.time.sleep") as sleep,
        ):
            from gamedays.service.venue_geocoding import geocode_address

            assert geocode_address("Somewhere") == (
                Decimal("1.000000"),
                Decimal("2.000000"),
            )
        sleep.assert_not_called()

    @patch("gamedays.service.venue_geocoding.requests.get")
    def test_lock_wait_gives_up_instead_of_violating_rate_limit(self, get):
        self.cache.add.return_value = False
        with patch(
            "gamedays.service.venue_geocoding.time.monotonic",
            side_effect=[0.0, 6.0],
        ):
            from gamedays.service.venue_geocoding import geocode_address

            assert geocode_address("Somewhere") is None
        get.assert_not_called()

    @patch("gamedays.service.venue_geocoding.requests.get")
    def test_lock_retry_waits_and_then_geocodes(self, get):
        self.cache.add.side_effect = [False, True]
        get.return_value = self._response(payload=[{"lat": "1", "lon": "2"}])
        with (
            patch(
                "gamedays.service.venue_geocoding.time.monotonic",
                side_effect=[0.0, 1.0, 1.0, 1.0],
            ),
            patch("gamedays.service.venue_geocoding.time.sleep") as sleep,
        ):
            from gamedays.service.venue_geocoding import geocode_address

            assert geocode_address("Somewhere") == (
                Decimal("1.000000"),
                Decimal("2.000000"),
            )
        sleep.assert_called_once_with(0.05)

    @patch("gamedays.service.venue_geocoding.requests.get")
    def test_non_200_response_is_a_failure(self, get):
        get.return_value = self._response(status_code=503, payload=[])
        from gamedays.service.venue_geocoding import geocode_address

        assert geocode_address("Somewhere") is None

    @patch("gamedays.service.venue_geocoding.requests.get")
    def test_request_exception_is_a_failure(self, get):
        import requests

        get.side_effect = requests.RequestException("boom")
        from gamedays.service.venue_geocoding import geocode_address

        assert geocode_address("Somewhere") is None

    @patch("gamedays.service.venue_geocoding.requests.get")
    def test_invalid_json_is_a_failure(self, get):
        get.return_value = self._response(payload=ValueError("not json"))
        from gamedays.service.venue_geocoding import geocode_address

        assert geocode_address("Somewhere") is None

    def test_parse_coordinates_rejects_malformed_payloads(self):
        from gamedays.service.venue_geocoding import _parse_coordinates

        assert _parse_coordinates(None) is None
        assert _parse_coordinates([]) is None
        assert _parse_coordinates(["not a dict"]) is None
        assert _parse_coordinates([{"lat": "1"}]) is None
        assert _parse_coordinates([{"lat": "nope", "lon": "2"}]) is None
        assert _parse_coordinates([{"lat": "91", "lon": "2"}]) is None
        assert _parse_coordinates([{"lat": "1", "lon": "181"}]) is None
        assert _parse_coordinates([{"lat": "1", "lon": "2"}]) == (
            Decimal("1.000000"),
            Decimal("2.000000"),
        )


class ClubVenueSyncTests(TestCase):
    @override_settings(
        VENUE_GEOCODING_ENABLED=True,
        VENUE_GEOCODING_USER_AGENT="LeagueSphere test agent",
    )
    def test_save_geocodes_venue_address(self):
        response = MagicMock(status_code=200)
        response.json.return_value = [{"lat": "48.371549", "lon": "10.898451"}]
        with patch(
            "gamedays.service.venue_geocoding.requests.get", return_value=response
        ) as get:
            with self.assertNumQueries(2):
                club = Club.objects.create(
                    name="Geocoded Club",
                    venue_street="Stadionallee 5",
                    venue_postal_code="86159",
                    venue_city="Augsburg",
                    venue_country="Deutschland",
                )
        assert club.venue_latitude == Decimal("48.371549")
        assert club.venue_longitude == Decimal("10.898451")
        assert club.venue_geocoded_address == (
            "Stadionallee 5, 86159 Augsburg, Deutschland"
        )
        get.assert_called_once()

    @override_settings(VENUE_GEOCODING_ENABLED=True)
    def test_unchanged_address_does_not_geocode_again(self):
        response = MagicMock(status_code=200)
        response.json.return_value = [{"lat": "48.0", "lon": "10.0"}]
        with patch(
            "gamedays.service.venue_geocoding.requests.get", return_value=response
        ) as get:
            club = Club.objects.create(
                name="Stable Club", venue_street="Street 1", venue_city="Augsburg"
            )
            with self.assertNumQueries(1):
                club.display_name = "Stable Brand"
                club.save()
        assert get.call_count == 1
        assert club.venue_latitude == Decimal("48.000000")

    @override_settings(VENUE_GEOCODING_ENABLED=True)
    def test_changed_address_regeocodes_and_failure_clears_coordinates(self):
        response = MagicMock(status_code=200)
        response.json.return_value = [{"lat": "48.0", "lon": "10.0"}]
        with patch(
            "gamedays.service.venue_geocoding.requests.get", return_value=response
        ) as get:
            club = Club.objects.create(
                name="Move Club", venue_street="Old Street 1", venue_city="Augsburg"
            )
            get.return_value = MagicMock(status_code=503)
            with self.assertNumQueries(1):
                club.venue_street = "New Street 2"
                club.save()
        assert get.call_count == 2
        assert club.venue_latitude is None
        assert club.venue_longitude is None
        assert club.venue_geocoded_address == "New Street 2, Augsburg"

    @override_settings(VENUE_GEOCODING_ENABLED=True)
    def test_manual_override_skips_geocoding(self):
        with patch("gamedays.service.venue_geocoding.requests.get") as get:
            with self.assertNumQueries(2):
                club = Club.objects.create(
                    name="Manual Club",
                    venue_street="Manual Street 1",
                    venue_latitude=Decimal("48.1"),
                    venue_longitude=Decimal("10.2"),
                    venue_coordinate_override=True,
                )
        get.assert_not_called()
        assert club.venue_latitude == Decimal("48.1")
        assert club.venue_longitude == Decimal("10.2")

    @override_settings(VENUE_GEOCODING_ENABLED=True)
    def test_manual_coordinates_without_flag_are_preserved(self):
        with patch("gamedays.service.venue_geocoding.requests.get") as get:
            with self.assertNumQueries(2):
                club = Club.objects.create(
                    name="Manual No Flag",
                    venue_street="Street 1",
                    venue_latitude=Decimal("48.1"),
                    venue_longitude=Decimal("10.2"),
                )
        get.assert_not_called()
        assert club.venue_latitude == Decimal("48.1")

    @override_settings(VENUE_GEOCODING_ENABLED=True)
    def test_clearing_the_venue_address_clears_auto_coordinates(self):
        response = MagicMock(status_code=200)
        response.json.return_value = [{"lat": "48.0", "lon": "10.0"}]
        with patch(
            "gamedays.service.venue_geocoding.requests.get", return_value=response
        ):
            club = Club.objects.create(
                name="Clear Club", venue_street="Street 1", venue_city="Augsburg"
            )
        with self.assertNumQueries(1):
            club.venue_street = ""
            club.venue_city = ""
            club.save()
        assert club.venue_latitude is None
        assert club.venue_longitude is None
        assert club.venue_geocoded_address == ""

    @override_settings(VENUE_GEOCODING_ENABLED=True)
    def test_clearing_without_previous_geocoding_keeps_manual_coordinates(self):
        club = Club(
            name="No Address",
            venue_latitude=Decimal("48.1"),
            venue_longitude=Decimal("10.2"),
        )
        with self.assertNumQueries(0):
            from gamedays.service.venue_geocoding import sync_club_venue

            assert sync_club_venue(club) is False
        assert club.venue_latitude == Decimal("48.1")

    @override_settings(VENUE_GEOCODING_ENABLED=False)
    def test_disabled_setting_leaves_existing_fields_untouched(self):
        club = Club(name="Disabled", venue_street="Street 1")
        with self.assertNumQueries(0):
            from gamedays.service.venue_geocoding import sync_club_venue

            assert sync_club_venue(club) is False
        assert club.venue_geocoded_address == ""

    @override_settings(VENUE_GEOCODING_ENABLED=True)
    def test_failed_geocoding_leaves_blank_coordinates_and_remembers_address(self):
        response = MagicMock(status_code=200)
        response.json.return_value = []
        with patch(
            "gamedays.service.venue_geocoding.requests.get", return_value=response
        ) as get:
            with self.assertNumQueries(2):
                club = Club.objects.create(
                    name="Failed Club",
                    venue_street="Unknown 9",
                    venue_city="Nowhere",
                )
            with self.assertNumQueries(1):
                club.name = "Failed Club Renamed"
                club.save()
        assert club.venue_latitude is None
        assert club.venue_longitude is None
        assert club.venue_geocoded_address == "Unknown 9, Nowhere"
        assert get.call_count == 1

    @override_settings(VENUE_GEOCODING_ENABLED=True)
    def test_partial_update_of_non_venue_fields_skips_geocoding(self):
        response = MagicMock(status_code=200)
        response.json.return_value = [{"lat": "48.0", "lon": "10.0"}]
        with patch(
            "gamedays.service.venue_geocoding.requests.get", return_value=response
        ) as get:
            with self.assertNumQueries(2):
                club = Club.objects.create(
                    name="Partial Club", venue_street="Street 1", venue_city="Augsburg"
                )
            assert get.call_count == 1
            with self.assertNumQueries(1):
                club.display_name = "Partial Brand"
                club.save(update_fields=["display_name"])
        assert get.call_count == 1

    @override_settings(VENUE_GEOCODING_ENABLED=True)
    def test_partial_update_of_venue_field_persists_new_coordinates(self):
        response = MagicMock(status_code=200)
        response.json.return_value = [{"lat": "48.0", "lon": "10.0"}]
        with patch(
            "gamedays.service.venue_geocoding.requests.get", return_value=response
        ) as get:
            with self.assertNumQueries(2):
                club = Club.objects.create(
                    name="Partial Venue Club",
                    venue_street="Street 1",
                    venue_city="Augsburg",
                )
            response.json.return_value = [{"lat": "49.0", "lon": "11.0"}]
            with self.assertNumQueries(1):
                club.venue_street = "Street 2"
                club.save(update_fields=["venue_street"])
        club.refresh_from_db()
        assert get.call_count == 2
        assert club.venue_latitude == Decimal("49.000000")
        assert club.venue_longitude == Decimal("11.000000")
        assert club.venue_geocoded_address == "Street 2, Augsburg"

    def test_clean_requires_a_complete_coordinate_pair(self):
        club = Club(
            name="Bad Pair",
            venue_latitude=Decimal("48.1"),
            venue_longitude=None,
        )
        with self.assertNumQueries(0):
            with self.assertRaises(ValidationError):
                club.clean()

    def test_clean_requires_coordinates_for_override(self):
        club = Club(
            name="Bad Override",
            venue_coordinate_override=True,
            venue_latitude=None,
            venue_longitude=None,
        )
        with self.assertNumQueries(0):
            with self.assertRaises(ValidationError):
                club.clean()

    def test_clean_accepts_complete_manual_override(self):
        club = Club(
            name="Good Override",
            venue_coordinate_override=True,
            venue_latitude=Decimal("48.1"),
            venue_longitude=Decimal("10.2"),
        )
        with self.assertNumQueries(0):
            club.clean()
