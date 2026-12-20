"""Club display values of the public game detail service (#3240)."""

from django.test import TestCase
from django.urls import reverse

from gamedays.constants import LEAGUE_GAMEDAY_GAME_DETAIL
from gamedays.models import (
    Club,
    Gameday,
    Gameinfo,
    Gameresult,
    Team,
    TeamCategory,
)
from gamedays.service.gameday_service import GamedayGameService
from gamedays.tests.setup_factories.db_setup import DBSetup
from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    GameresultFactory,
    GameinfoFactory,
    TeamFactory,
)


def badge(value):
    return str(dict(TeamCategory.choices)[value])


class ClubDisplayCase(TestCase):
    """One game with a home and an away team that tests can club/categorise."""

    def setUp(self):
        self.gameday = GamedayFactory(status=Gameday.STATUS_PUBLISHED)
        self.game = GameinfoFactory(gameday=self.gameday)
        self.home = TeamFactory(name="Home Club Team", description="Home Club U13")
        self.away = TeamFactory(name="Away Club Team", description="Away Club")
        GameresultFactory(gameinfo=self.game, team=self.home, isHome=True)
        GameresultFactory(gameinfo=self.game, team=self.away, isHome=False)

    def service(self):
        return GamedayGameService(self.game.pk)

    def page(self):
        return self.client.get(
            reverse(
                LEAGUE_GAMEDAY_GAME_DETAIL,
                kwargs={"gameday_pk": self.gameday.pk, "pk": self.game.pk},
            )
        )


class TestGamedayGameDetailClubDisplay(ClubDisplayCase):
    # query-assertion-exempt: asserts the display values of the service, not a query budget
    def test_club_and_category_show_the_club_with_the_badge(self):
        club = Club.objects.create(name="Display Club")
        Team.objects.filter(pk=self.home.pk).update(
            club=club, category=TeamCategory.YOUTH_U13
        )

        display = self.service().fan_display

        assert display["home_club"] == "Display Club"
        assert str(display["home_category"]) == badge(TeamCategory.YOUTH_U13)
        assert display["away_club"] == "Away Club"
        assert display["away_category"] == ""

    # query-assertion-exempt: asserts the display values of the service, not a query budget
    def test_a_club_without_a_category_keeps_the_full_description(self):
        club = Club.objects.create(name="Display Club")
        Team.objects.filter(pk=self.home.pk).update(club=club)

        display = self.service().fan_display

        # the rollout assigns no category: dropping U13 would hide which team
        # of the club plays
        assert display["home_club"] == "Home Club U13"
        assert display["home_category"] == ""

    # query-assertion-exempt: asserts the display values of the service, not a query budget
    def test_a_category_without_a_club_does_not_duplicate_the_badge(self):
        Team.objects.filter(pk=self.home.pk).update(category=TeamCategory.YOUTH_U13)

        display = self.service().fan_display

        # the description already carries the class; a badge would repeat it
        assert display["home_club"] == "Home Club U13"
        assert display["home_category"] == ""

    # query-assertion-exempt: rendered heading, not a query budget
    def test_the_public_heading_keeps_the_description_without_a_badge(self):
        club = Club.objects.create(name="Display Club")
        Team.objects.filter(pk=self.home.pk).update(club=club)

        response = self.page()

        assert response.status_code == 200
        self.assertContains(response, "<b>Home Club U13</b>")
        self.assertNotContains(response, "<b>Display Club</b>")

    # query-assertion-exempt: rendered heading, not a query budget
    def test_the_public_heading_shows_club_and_badge(self):
        club = Club.objects.create(name="Display Club")
        Team.objects.filter(pk=self.home.pk).update(
            club=club, category=TeamCategory.YOUTH_U13
        )

        response = self.page()

        assert response.status_code == 200
        self.assertContains(response, "<b>Display Club</b>")
        self.assertContains(response, badge(TeamCategory.YOUTH_U13))
        self.assertNotContains(response, "<b>Home Club U13</b>")


class TestGamedayGameServicePlaceholderFallbacks(TestCase):
    def setUp(self):
        self.gameday = GamedayFactory(status=Gameday.STATUS_PUBLISHED)
        self.game = GameinfoFactory(gameday=self.gameday)

    # query-assertion-exempt: branch coverage of an empty game
    def test_a_game_without_results_keeps_the_default_names(self):
        service = GamedayGameService(self.game.pk)

        assert service.home_team_name == "Home Team"
        assert service.away_team_name == "Away Team"

    # query-assertion-exempt: branch coverage of the placeholder fallback
    def test_a_home_result_without_a_team_uses_the_placeholder(self):
        GameresultFactory(gameinfo=self.game, team=None, isHome=True)

        service = GamedayGameService(self.game.pk)

        assert service.home_team_name

    # query-assertion-exempt: branch coverage of the placeholder fallback
    def test_an_away_result_without_a_team_uses_the_placeholder(self):
        GameresultFactory(gameinfo=self.game, team=None, isHome=False)

        service = GamedayGameService(self.game.pk)

        assert service.away_team_name

    # query-assertion-exempt: branch coverage of the placeholder fallback
    def test_a_game_without_away_rows_uses_the_placeholder(self):
        GameresultFactory(
            gameinfo=self.game, team=TeamFactory(name="Only Home"), isHome=True
        )

        service = GamedayGameService(self.game.pk)

        assert service.away_team_name
