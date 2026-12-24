"""Filter values that used to answer with a 500 on the statistics APIs."""

from datetime import date

import pytest
from django.contrib.auth.models import User
from django.test import TestCase
from rest_framework.test import APIClient

from gamedays.tests.setup_factories.factories import GamedayFactory
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from journey.api.creation_stats import GameCreationStatsService
from journey.api.officials_selfservice_stats import _parse_season


class GameCreationStatsFilterTest(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.client.force_authenticate(User.objects.create_user("reader"))
        self.gameday = GamedayFactory(date=date.today())
        pin_request_path_caches()

    def test_filters_match_a_name_or_an_id_and_take_any_text(self):
        league = self.gameday.league
        for value, total, queries in (
            ("no such league", 0, 5),
            ("9" * 20, 0, 5),
            (league.name, 1, 7),
            (str(league.pk), 1, 7),
        ):
            with self.subTest(value), self.assertNumQueries(queries):
                response = self.client.get(
                    "/api/journey/gameday-creation-stats/",
                    {"league": value, "days": "7"},
                )
                assert response.status_code == 200
                assert response.data["summary"]["7"]["total"] == total

    def test_the_service_defaults_to_the_three_windows(self):
        with self.assertNumQueries(18):
            stats = GameCreationStatsService.get_stats().to_dict()
        assert list(stats["summary"]) == ["7", "30", "90"]

    def test_the_season_filter_takes_any_text_too(self):
        with self.assertNumQueries(5):
            response = self.client.get(
                "/api/journey/gameday-creation-stats/", {"season": "x", "days": "7"}
            )
        assert response.status_code == 200


@pytest.mark.parametrize("raw", ["abc", "0", "9" * 20])
def test_an_impossible_season_is_refused(raw):
    with pytest.raises(ValueError):
        _parse_season(raw)


def test_a_season_is_read_and_defaults_to_today():
    assert _parse_season("2025") == 2025
    assert _parse_season("") == date.today().year
