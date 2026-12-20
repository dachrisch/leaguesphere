"""Club display values of the public game detail service (#3240)."""

from django.test import TestCase

from gamedays.models import Club, Gameday, Gameinfo, Gameresult, TeamCategory
from gamedays.service.gameday_service import GamedayGameService
from gamedays.tests.setup_factories.db_setup import DBSetup
from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    GameresultFactory,
    GameinfoFactory,
    TeamFactory,
)


class TestGamedayGameDetailClubDisplay(TestCase):
    # query-assertion-exempt: asserts the display values of the service, not a query budget
    def test_the_service_carries_club_and_category(self):
        gameday = DBSetup().g62_finished()
        game = Gameinfo.objects.filter(gameday=gameday.pk).first()
        home = Gameresult.objects.filter(gameinfo=game, isHome=True).first()
        club = Club.objects.create(name="Display Club")
        home.team.club = club
        home.team.category = TeamCategory.YOUTH_U13
        home.team.save()

        ggs = GamedayGameService(game.pk)

        assert ggs.home_team_club == "Display Club"
        assert str(ggs.home_team_category) == str(
            dict(TeamCategory.choices)[TeamCategory.YOUTH_U13]
        )
        assert ggs.away_team_club == ""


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
