"""Club display fields and freshness of the public snapshot teams map (#3240)."""

from django.core.cache import caches
from django.test import override_settings
from rest_framework import status
from rest_framework.test import APITestCase

from gamedays.api.tests.test_snapshot import LOC_MEM_CACHES, SNAPSHOT_URL
from gamedays.models import Gameday, Team, TeamCategory
from gamedays.tests.setup_factories.factories import (
    ClubFactory,
    GamedayFactory,
    GameresultFactory,
    GameinfoFactory,
    TeamFactory,
)
from django.core.files.base import ContentFile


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
        Team.objects.filter(pk=self.away.pk).update(is_sg=True, club=None)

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

    # query-assertion-exempt: payload contract; test_snapshot_public_api pins the query count
    def test_teams_map_serves_the_additive_resolved_display_fields(self):
        club = ClubFactory(name="SV BVB 49 e.V.", display_name="Lichtenberg Lions")
        self.home.club = club
        self.home.category = TeamCategory.YOUTH_U13
        self.home.save()
        self.away.display_name = "Lichtenberg Lions II"
        self.away.category = TeamCategory.ADULTS
        self.away.save()

        response = self.client.get(SNAPSHOT_URL, {"include": "teams"})

        team = response.data["teams"][str(self.home.pk)]
        # existing contract fields stay in place
        assert team["description"] == "Nürnberg Renegades"
        assert team["category"] == "u13"
        assert team["club"] == club.pk
        assert team["club_name"] == "Lichtenberg Lions"
        # additive display fields are language-independent
        assert team["display_name"] == "Lichtenberg Lions"
        assert team["display_badge"] == "u13"
        assert team["display_suffix"] == ""
        other = response.data["teams"][str(self.away.pk)]
        assert other["display_name"] == "Lichtenberg Lions II"
        assert other["display_badge"] == ""
        assert other["display_suffix"] == ""

    # query-assertion-exempt: payload contract; test_snapshot_public_api pins the query count
    def test_teams_map_disambiguates_duplicate_brands_with_badges_or_suffix(self):
        club = ClubFactory(name="Augsburg Centurions")
        self.home.club = club
        self.home.category = TeamCategory.ADULTS
        self.home.save()
        self.away.club = club
        self.away.category = TeamCategory.YOUTH_U13
        self.away.save()

        response = self.client.get(SNAPSHOT_URL, {"include": "teams"})

        home = response.data["teams"][str(self.home.pk)]
        away = response.data["teams"][str(self.away.pk)]
        assert home["display_name"] == "Augsburg Centurions"
        assert home["display_badge"] == "adults"
        assert away["display_name"] == "Augsburg Centurions"
        assert away["display_badge"] == "u13"

    # query-assertion-exempt: payload contract; test_snapshot_public_api pins the query count
    def test_teams_map_uses_stable_id_suffixes_for_categoryless_collisions(self):
        from gamedays.service.fan_display import _roman, resolve_fan_displays

        club = ClubFactory(name="Collision Club")
        self.home.club = club
        self.home.category = ""
        self.home.description = "Collision Club A"
        self.home.save()
        self.away.club = club
        self.away.category = ""
        self.away.description = "Collision Club B"
        self.away.save()

        response = self.client.get(SNAPSHOT_URL, {"include": "teams"})

        home = response.data["teams"][str(self.home.pk)]
        away = response.data["teams"][str(self.away.pk)]
        assert home["display_suffix"] == _roman(self.home.pk)
        assert away["display_suffix"] == _roman(self.away.pk)
        assert home["display_suffix"] != away["display_suffix"]
        pair = resolve_fan_displays([self.home, self.away])
        assert pair[self.home.pk].full_name == (
            f"Collision Club {home['display_suffix']}"
        )
        assert pair[self.away.pk].full_name == (
            f"Collision Club {away['display_suffix']}"
        )

    # query-assertion-exempt: payload contract; test_snapshot_public_api pins the query count
    def test_teams_map_uses_the_club_logo_fallback_but_never_for_an_sg(self):
        club = ClubFactory(name="Logo Club")
        club.logo.save("club.png", ContentFile(b"club"), save=True)
        self.addCleanup(lambda: club.logo.delete(save=False))
        self.home.club = club
        self.home.save()
        sg = TeamFactory(
            name="SG Display", description="SG Display", is_sg=True, category=""
        )
        other = ClubFactory(name="SG Member")
        other.logo.save("member.png", ContentFile(b"member"), save=True)
        self.addCleanup(lambda: other.logo.delete(save=False))
        sg.sg_clubs.add(club, other)

        response = self.client.get(
            SNAPSHOT_URL,
            {"include": "teams", "team": [str(self.home.pk), str(sg.pk)]},
        )

        assert response.data["teams"][str(self.home.pk)]["logo"].endswith("/club.png")
        assert response.data["teams"][str(sg.pk)]["logo"] is None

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

    # query-assertion-exempt: ETag freshness, not a query budget
    def test_team_and_club_display_name_edits_change_the_teams_etag(self):
        club = ClubFactory(name="ETag Brand Club")
        self.home.club = club
        self.home.save()
        etag = self.client.get(SNAPSHOT_URL, {"include": "teams"})["ETag"]

        self.home.display_name = "Lichtenberg Lions"
        self.home.save()
        caches["snapshot"].clear()
        assert (
            self.client.get(
                SNAPSHOT_URL,
                {"include": "teams"},
                HTTP_IF_NONE_MATCH=etag,
            ).status_code
            == status.HTTP_200_OK
        )
        etag = self.client.get(SNAPSHOT_URL, {"include": "teams"})["ETag"]

        club.display_name = "Lichtenberg Lions e.V. Brand"
        club.save()
        caches["snapshot"].clear()
        assert (
            self.client.get(
                SNAPSHOT_URL,
                {"include": "teams"},
                HTTP_IF_NONE_MATCH=etag,
            ).status_code
            == status.HTTP_200_OK
        )
