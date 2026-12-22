"""R5-1: the game-progress feed stays "published only" while the visibility
area is off; its league/season filters are pinned here (the view's queryset
changed in R5-1)."""

from datetime import date, time

from django.contrib.auth.models import User
from django.test import TestCase
from rest_framework.test import APIClient

from gamedays.models import Gameday, League, Season


class GameProgressViewSetFilterTests(TestCase):
    def setUp(self):
        self.author = User.objects.create_user(username="progress-author")
        self.season = Season.objects.create(name="2026", slug="2026")
        self.league = League.objects.create(name="Progress League", slug="progress")
        self.today = date.today()
        self.client = APIClient()
        self.client.force_authenticate(self.author)
        Gameday.objects.create(
            name="Progress Day",
            season=self.season,
            league=self.league,
            date=self.today,
            start=time(10, 0),
            author=self.author,
            status=Gameday.STATUS_PUBLISHED,
        )
        Gameday.objects.create(
            name="A Draft",
            season=self.season,
            league=self.league,
            date=self.today,
            start=time(11, 0),
            author=self.author,
            status=Gameday.STATUS_DRAFT,
        )

    def test_league_and_season_filters_and_drafts_are_hidden(self):
        # warm the process-level caches (health probe, site config)
        self.client.get("/api/game-progress/")
        with self.assertNumQueries(11):
            unfiltered = self.client.get("/api/game-progress/")
        with self.assertNumQueries(11):
            filtered = self.client.get(
                "/api/game-progress/",
                {"league": "Progress", "season": "2026"},
            )
        names = [row["name"] for row in unfiltered.json()["results"]]
        assert names == ["Progress Day"]  # the draft is never public
        filtered_names = [row["name"] for row in filtered.json()["results"]]
        assert filtered_names == ["Progress Day"]

    def test_anonymous_is_refused(self):
        anonymous = APIClient()
        with self.assertNumQueries(1):
            response = anonymous.get("/api/game-progress/")
        assert response.status_code == 401
