"""Former-name hint in the liveticker team envelope (#3266)."""

from datetime import date

from django.test import TestCase

from gamedays.models import TeamNameHistory
from gamedays.tests.setup_factories.factories import GamedayFactory
from liveticker.service.liveticker_service import LivetickerService
from liveticker.tests.event_feed_support import make_live_game


class FormerlyHintTest(TestCase):
    # query-assertion-exempt: helper branch coverage, no feed query budget
    def test_apply_formerly_names_handles_missing_team_ids(self):
        service = LivetickerService([], [], [])
        service._apply_formerly_names([])
        games = [
            {
                "id_home": None,
                "id_away": None,
                "full_name_home": "Home",
                "name_home": "Home",
                "full_name_away": "Away",
                "name_away": "Away",
            }
        ]
        service._apply_formerly_names(games)
        assert games[0]["formerly_home"] == ""
        assert games[0]["formerly_away"] == ""

    def test_renamed_team_carries_formerly_hint(self):
        gameday = GamedayFactory()
        _, home, _ = make_live_game("hint", gameday=gameday)
        TeamNameHistory.objects.create(
            team=home,
            description="Old Home",
            name="Old",
            valid_until=date(2026, 1, 1),
        )
        with self.assertNumQueries(7):
            payload = LivetickerService([], [], [gameday.pk]).get_liveticker_as_json()
        assert payload[0]["home"]["formerly"] == "Old Home"
        assert "formerly" not in payload[0]["away"]
