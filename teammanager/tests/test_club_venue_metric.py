"""Club page hosted-gamedays metric with the structured venue FK (#3245)."""

from django.test import TestCase
from django.urls import reverse

from gamedays.models import Club, Gameday
from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    LeagueFactory,
    SeasonFactory,
)
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches


class ClubVenueMetricTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.season = SeasonFactory(name="2029")
        cls.league = LeagueFactory(name="Metric League")
        cls.club = Club.objects.create(
            name="Metric Club",
            slug="metric-club",
            venue_name="Metric Park",
            venue_street="Metric Street 1",
        )

    def test_structured_venue_and_text_fallback_are_counted_but_drafts_hidden(self):
        GamedayFactory(
            season=self.season,
            league=self.league,
            address="Unrelated text",
            venue=self.club,
            status=Gameday.STATUS_PUBLISHED,
        )
        GamedayFactory(
            season=self.season,
            league=self.league,
            address="Metric Park, Gate 1",
            venue=None,
            status=Gameday.STATUS_PUBLISHED,
        )
        GamedayFactory(
            season=self.season,
            league=self.league,
            address="Unrelated text",
            venue=self.club,
            status=Gameday.STATUS_DRAFT,
        )
        pin_request_path_caches()
        url = reverse("club-detail", kwargs={"slug": self.club.slug})
        with self.assertNumQueries(5):
            response = self.client.get(url)
        assert response.status_code == 200
        assert response.context["metrics"]["gamedays_hosted"] == 2
