"""Structured gameday venue matching and address inheritance (#3245)."""

from importlib import import_module

from django.apps import apps as django_apps
from django.contrib.auth.models import User
from django.test import TestCase

from gamedays.forms import GamedayForm, GamedayFormContext
from gamedays.models import Club, Gameday
from gamedays.service.club_metrics import venue_gameday_q
from gamedays.tests.setup_factories.factories import (
    ClubFactory,
    GamedayFactory,
    LeagueFactory,
    SeasonFactory,
)


class VenueGamedayQueryTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.season = SeasonFactory(name="2026")
        cls.league = LeagueFactory(name="Venue Query League")
        cls.author = User.objects.create_user("venue-query-author")
        cls.club = ClubFactory(
            name="Structured Club",
            venue_name="Old Name",
        )
        cls.other_club = ClubFactory(name="Other Venue Club", venue_name="Other Park")

    def gameday(self, **kwargs):
        kwargs.setdefault("season", self.season)
        kwargs.setdefault("league", self.league)
        kwargs.setdefault("author", self.author)
        return GamedayFactory(**kwargs)

    def test_club_without_venue_has_no_venue_query(self):
        club = ClubFactory(name="No Venue Query Club")
        with self.assertNumQueries(0):
            assert venue_gameday_q(club) is None

    def test_structured_venue_wins_even_when_address_text_differs(self):
        with self.assertNumQueries(1):
            structured = self.gameday(
                address="Some completely different text", venue=self.club
            )
        with self.assertNumQueries(1):
            legacy = self.gameday(address="Old Name, Gate 1")
        with self.assertNumQueries(1):
            self.gameday(address="Old Name, Gate 2", venue=self.other_club)
        query = venue_gameday_q(self.club)
        with self.assertNumQueries(1):
            matched = set(Gameday.objects.filter(query).values_list("pk", flat=True))
        assert matched == {structured.pk, legacy.pk}


class GamedayVenueInheritanceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.season = SeasonFactory(name="2027")
        cls.league = LeagueFactory(name="Inheritance League")
        cls.author = User.objects.create_user("inheritance-author")
        cls.club = Club.objects.create(
            name="Inheritance Club",
            venue_name="Sportpark Süd",
            venue_street="Stadionallee 5",
            venue_postal_code="86159",
            venue_city="Augsburg",
            venue_country="Deutschland",
        )

    def gameday(self, **kwargs):
        kwargs.setdefault("season", self.season)
        kwargs.setdefault("league", self.league)
        kwargs.setdefault("author", self.author)
        return GamedayFactory(**kwargs)

    def test_blank_address_inherits_the_venue_address(self):
        with self.assertNumQueries(1):
            gameday = self.gameday(venue=self.club, address="")
        assert gameday.address == (
            "Sportpark Süd, Stadionallee 5, 86159 Augsburg, Deutschland"
        )

    def test_explicit_address_is_not_overwritten(self):
        with self.assertNumQueries(1):
            gameday = self.gameday(venue=self.club, address="Own Address")
        assert gameday.address == "Own Address"

    def test_venue_only_assignment_inherits_on_partial_save(self):
        with self.assertNumQueries(1):
            gameday = self.gameday(address="")
        with self.assertNumQueries(1):
            gameday.venue = self.club
            gameday.save(update_fields=["venue"])
        gameday.refresh_from_db()
        assert gameday.address.startswith("Sportpark Süd")

    def test_unrelated_partial_save_does_not_touch_address(self):
        with self.assertNumQueries(1):
            gameday = self.gameday(venue=self.club, address="Own Address")
        with self.assertNumQueries(1):
            gameday.name = "Renamed"
            gameday.save(update_fields=["name"])
        assert gameday.address == "Own Address"


class VenueBackfillMigrationTests(TestCase):
    def test_backfill_links_only_unambiguous_venues(self):
        season = SeasonFactory(name="2030")
        league = LeagueFactory(name="Backfill League")
        author = User.objects.create_user("backfill-author")
        alpha = ClubFactory(name="Alpha Club", venue_name="Alpha Park")
        ClubFactory(name="Shared One", venue_name="Shared Park")
        ClubFactory(name="Shared Two", venue_name="Shared Park")
        unique = GamedayFactory(
            season=season,
            league=league,
            author=author,
            address="Alpha Park, Gate 1",
        )
        ambiguous = GamedayFactory(
            season=season,
            league=league,
            author=author,
            address="Shared Park",
        )
        unmatched = GamedayFactory(
            season=season,
            league=league,
            author=author,
            address="Nowhere",
        )
        migration = import_module("gamedays.migrations.0065_venue_map")
        with self.assertNumQueries(3):
            migration.backfill_gameday_venues(django_apps, None)
        unique.refresh_from_db()
        ambiguous.refresh_from_db()
        unmatched.refresh_from_db()
        assert unique.venue_id == alpha.pk
        assert ambiguous.venue_id is None
        assert unmatched.venue_id is None


class GamedayFormVenueTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.season = SeasonFactory(name="2028")
        cls.league = LeagueFactory(name="Form Venue League")
        cls.user = User.objects.create_user("form-venue-user")
        cls.club = ClubFactory(
            name="Form Venue Club",
            venue_name="Form Park",
            venue_street="Form Street 1",
        )

    def test_form_exposes_optional_venue_and_saves_inherited_address(self):
        data = {
            "name": "Venue Gameday",
            "season": self.season.pk,
            "league": self.league.pk,
            "date": "2028-05-01",
            "start": "10:00",
            "venue": self.club.pk,
            "address": "",
        }
        with self.assertNumQueries(8):
            form = GamedayForm(data=data, context=GamedayFormContext(author=self.user))
            assert form.is_valid(), form.errors
            gameday = form.save()
        assert gameday.venue == self.club
        assert gameday.address == "Form Park, Form Street 1"
