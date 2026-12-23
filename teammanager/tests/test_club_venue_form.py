"""Club venue coordinates and manual override on the club edit form (#3245)."""

from decimal import Decimal

from django.test import TestCase

from gamedays.models import Club, ClubHistoryEntry
from gamedays.tests.setup_factories.factories import AssociationFactory
from teammanager.views import ClubForm


class ClubVenueFormTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.association = AssociationFactory(abbr="VNM", name="Venue Form Assoc")
        cls.club = Club.objects.create(
            name="Venue Form Club",
            venue_name="Sportpark",
            venue_street="Stadionallee 5",
            venue_postal_code="86159",
            venue_city="Augsburg",
            venue_country="Deutschland",
        )

    def form_data(self, **overrides):
        data = {
            "name": self.club.name,
            "display_name": "",
            "homepage": "",
            "street": "",
            "postal_code": "",
            "city": "",
            "country": "",
            "venue_name": self.club.venue_name,
            "venue_street": self.club.venue_street,
            "venue_postal_code": self.club.venue_postal_code,
            "venue_city": self.club.venue_city,
            "venue_country": self.club.venue_country,
            "venue_latitude": "48.371549",
            "venue_longitude": "10.898451",
            "venue_coordinate_override": "on",
            "association": self.association.pk,
        }
        data.update(overrides)
        return data

    def test_form_exposes_venue_coordinate_fields(self):
        with self.assertNumQueries(0):
            form = ClubForm(instance=self.club)
        assert "venue_latitude" in form.fields
        assert "venue_longitude" in form.fields
        assert "venue_coordinate_override" in form.fields
        assert form.fields["venue_coordinate_override"].help_text == ""

    def test_form_accepts_manual_coordinates_with_override(self):
        with self.assertNumQueries(3):
            form = ClubForm(data=self.form_data(), instance=self.club)
            assert form.is_valid(), form.errors
        assert form.cleaned_data["venue_latitude"] == Decimal("48.371549")
        assert form.cleaned_data["venue_longitude"] == Decimal("10.898451")
        assert form.cleaned_data["venue_coordinate_override"] is True

    def test_override_without_coordinates_is_rejected(self):
        with self.assertNumQueries(3):
            form = ClubForm(
                data=self.form_data(
                    venue_latitude="",
                    venue_longitude="",
                ),
                instance=self.club,
            )
            assert not form.is_valid()
        assert "venue_coordinate_override" in form.errors

    def test_only_one_coordinate_is_rejected(self):
        with self.assertNumQueries(3):
            form = ClubForm(
                data=self.form_data(venue_longitude=""),
                instance=self.club,
            )
            assert not form.is_valid()
        assert "venue_latitude" in form.errors

    def test_out_of_range_coordinates_are_rejected(self):
        with self.assertNumQueries(3):
            form = ClubForm(
                data=self.form_data(venue_latitude="91", venue_longitude="181"),
                instance=self.club,
            )
            assert not form.is_valid()
        assert "venue_latitude" in form.errors
        assert "venue_longitude" in form.errors

    def test_form_saves_manual_coordinates_and_audits_them(self):
        with self.assertNumQueries(3):
            form = ClubForm(data=self.form_data(), instance=self.club)
            assert form.is_valid(), form.errors
        with self.assertNumQueries(1):
            saved = form.save()
        saved.refresh_from_db()
        assert saved.venue_latitude == Decimal("48.371549")
        assert saved.venue_longitude == Decimal("10.898451")
        assert saved.venue_coordinate_override is True
