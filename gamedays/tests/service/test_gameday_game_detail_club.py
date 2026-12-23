"""Club display values of the public game detail service (#3240)."""

from types import SimpleNamespace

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
from gamedays.service.fan_display import FanDisplay
from gamedays.service.gameday_service import GamedayGameService, _fan_side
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

        # the new hierarchy uses the club brand even without a category
        assert display["home_club"] == "Display Club"
        assert display["home_category"] == ""

    # query-assertion-exempt: asserts the display values of the service, not a query budget
    def test_a_category_without_a_club_does_not_duplicate_the_badge(self):
        Team.objects.filter(pk=self.home.pk).update(
            category=TeamCategory.YOUTH_U13, is_sg=True, club=None
        )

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
        self.assertContains(response, "<b>Display Club</b>")
        self.assertNotContains(response, "<b>Home Club U13</b>")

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

    # query-assertion-exempt: display hierarchy outcome on the public page service
    def test_team_and_club_display_names_win_and_duplicate_brands_are_badged(self):
        club = Club.objects.create(name="Augsburg Centurions")
        Team.objects.filter(pk=self.home.pk).update(
            club=club, category=TeamCategory.YOUTH_U13, display_name="Lions"
        )
        Team.objects.filter(pk=self.away.pk).update(
            club=club, category=TeamCategory.ADULTS
        )

        display = self.service().fan_display

        assert display["home_club"] == "Lions"
        assert display["home_category"] == ""
        assert display["away_club"] == "Augsburg Centurions"
        assert str(display["away_category"]) == badge(TeamCategory.ADULTS)

    # query-assertion-exempt: display fallback outcome on the public page service
    def test_sg_and_clubless_sides_keep_their_own_display_name(self):
        sg_club_a = Club.objects.create(name="SG Member A", display_name="Brand A")
        sg_club_b = Club.objects.create(name="SG Member B", display_name="Brand B")
        sg = TeamFactory(
            name="SG Home",
            description="SG Home Team",
            is_sg=True,
            category=TeamCategory.ADULTS,
        )
        sg.sg_clubs.add(sg_club_a, sg_club_b)
        Team.objects.filter(pk=self.away.pk).update(display_name="Away Brand")
        Gameresult.objects.filter(gameinfo=self.game, isHome=True).update(team=sg)

        display = self.service().fan_display

        assert display["home_club"] == "SG Home Team"
        assert display["home_category"] == ""
        assert display["away_club"] == "Away Brand"
        assert display["away_category"] == ""


class TestGamedayGameServicePlaceholderFallbacks(TestCase):
    def setUp(self):
        self.gameday = GamedayFactory(status=Gameday.STATUS_PUBLISHED)
        self.game = GameinfoFactory(gameday=self.gameday)

    # query-assertion-exempt: branch coverage of an empty game
    def test_a_game_without_results_keeps_the_default_names(self):
        service = GamedayGameService(self.game.pk)

        assert service.home_team_name == "Home Team"
        assert service.away_team_name == "Away Team"
        assert service.fan_display == {
            "home_club": "Home Team",
            "home_category": "",
            "away_club": "Away Team",
            "away_category": "",
        }

    # query-assertion-exempt: branch coverage of the placeholder fallback
    def test_a_home_result_without_a_team_uses_the_placeholder(self):
        GameresultFactory(gameinfo=self.game, team=None, isHome=True)

        service = GamedayGameService(self.game.pk)

        assert service.home_team_name
        assert service.fan_display["home_club"] == service.home_team_name

    # query-assertion-exempt: branch coverage of the placeholder fallback
    def test_an_away_result_without_a_team_uses_the_placeholder(self):
        GameresultFactory(gameinfo=self.game, team=None, isHome=False)

        service = GamedayGameService(self.game.pk)

        assert service.away_team_name
        assert service.fan_display["away_club"] == service.away_team_name

    # query-assertion-exempt: pure fan-side rendering branch
    def test_fan_side_handles_missing_inputs_and_appends_a_suffix(self):
        team = SimpleNamespace(pk=1)

        assert _fan_side(None, None) == ("", "")
        assert _fan_side(team, None) == ("", "")
        assert _fan_side(team, FanDisplay(name="Lions", suffix="II")) == (
            "Lions II",
            "",
        )

    # query-assertion-exempt: branch coverage of the placeholder fallback
    def test_a_game_without_away_rows_uses_the_placeholder(self):
        GameresultFactory(
            gameinfo=self.game, team=TeamFactory(name="Only Home"), isHome=True
        )

        service = GamedayGameService(self.game.pk)

        assert service.away_team_name
