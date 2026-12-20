"""Club display fields and freshness of the public snapshot teams map (#3240)."""

from django.core.cache import caches
from django.test import override_settings
from rest_framework import status
from rest_framework.test import APITestCase

from gamedays.api.tests.test_snapshot import LOC_MEM_CACHES, SNAPSHOT_URL
from gamedays.models import Gameday, TeamCategory
from gamedays.tests.setup_factories.factories import (
    ClubFactory,
    GamedayFactory,
    GameresultFactory,
    GameinfoFactory,
    TeamFactory,
)


@override_settings(CACHES=LOC_MEM_CACHES)
class SnapshotClubDisplayTest(APITestCase):
    def setUp(self):
        caches["snapshot"].clear()
        caches["default"].clear()
        self.home = TeamFactory(name="Nürn", description="Nürnberg Renegades")
        self.away = TeamFactory(name="Spatz4", description="Munich Spatzen 4")
        gameday = GamedayFactory(status=Gameday.STATUS_PUBLISHED)
        game = GameinfoFactory(gameday=gameday, officials=self.home)
        GameresultFactory(gameinfo=game, team=self.home, isHome=True, fh=13, sh=0, pa=6)
        GameresultFactory(
            gameinfo=game, team=self.away, isHome=False, fh=6, sh=0, pa=13
        )

    # query-assertion-exempt: payload contract; test_snapshot_public_api pins the query count
    def test_teams_map_carries_the_club_display_fields(self):
        club = ClubFactory(name="Nürnberg Renegades Club")
        self.home.club = club
        self.home.category = TeamCategory.YOUTH_U13
        self.home.save()

        response = self.client.get(SNAPSHOT_URL, {"include": "teams"})

        team = response.data["teams"][str(self.home.pk)]
        assert team["club"] == club.pk
        assert team["club_name"] == "Nürnberg Renegades Club"
        assert team["category"] == "u13"
        # the cached payload has no language in its key: the label is the
        # client's job, a translated one would leak between languages
        assert "category_label" not in team
        other = response.data["teams"][str(self.away.pk)]
        assert other["club"] is None
        assert other["club_name"] == "Munich Spatzen 4"
        assert other["category"] == ""

    # query-assertion-exempt: ETag freshness, not a query budget
    def test_club_edit_changes_the_teams_etag(self):
        club = ClubFactory(name="Old Club Name")
        self.home.club = club
        self.home.save()
        with_teams = self.client.get(SNAPSHOT_URL, {"include": "teams"})
        without_teams = self.client.get(SNAPSHOT_URL, {"include": "games"})

        club.name = "New Club Name"
        club.save()
        caches["snapshot"].clear()

        assert (
            self.client.get(
                SNAPSHOT_URL,
                {"include": "teams"},
                HTTP_IF_NONE_MATCH=with_teams["ETag"],
            ).status_code
            == status.HTTP_200_OK
        )
        assert (
            self.client.get(
                SNAPSHOT_URL,
                {"include": "games"},
                HTTP_IF_NONE_MATCH=without_teams["ETag"],
            ).status_code
            == status.HTTP_304_NOT_MODIFIED
        )
