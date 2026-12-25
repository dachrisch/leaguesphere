"""``GET /api/game/<id>/summary`` backs the scorecard's deep link.

The field app is one page and normally reaches a game through its gameday, so
a link that names the game directly needs the game row *and* the gameday it
belongs to. The row is built from the game itself: the games-to-whistle list
only holds games still to be played, and the organisation opens the link after
the game more often than before it.
"""

from http import HTTPStatus

from django_webtest import WebTest
from rest_framework.reverse import reverse

from gamedays.models import Gameinfo, Gameresult
from gamedays.tests.setup_factories.db_setup import DBSetup
from passcheck.models import PasscheckVerification

SUMMARY_URL = "api-game-summary"


class TestGameSummary(WebTest):
    def setUp(self):
        self.gameday = DBSetup().g62_status_empty()
        self.game = Gameinfo.objects.filter(gameday=self.gameday).first()

    def _summary(self, game_id=None):
        return self.app.get(
            reverse(SUMMARY_URL, kwargs={"pk": game_id or self.game.pk}),
            headers=DBSetup().get_token_header(),
            expect_errors=True,
        )

    def test_returns_the_games_list_row_and_its_gameday(self):
        response = self._summary()

        assert response.status_code == HTTPStatus.OK
        body = response.json
        assert body["game"]["id"] == self.game.pk
        assert body["game"]["field"] == self.game.field
        assert body["game"]["stage"] == self.game.stage
        assert body["game"]["stage_category"] == "preliminary"
        assert body["gameday"]["id"] == self.gameday.pk
        assert body["gameday"]["name"] == self.gameday.name
        assert body["gameday"]["league_display"] == self.gameday.league.name

    # query-assertion-exempt: pre-existing test in a file touched for additive display names
    def test_row_carries_the_passcheck_state_like_the_list(self):
        for result in Gameresult.objects.filter(gameinfo=self.game):
            PasscheckVerification.objects.create(
                gameday=self.gameday,
                team=result.team,
                official_name="Kontrolle",
                user=self.gameday.author,
            )

        assert self._summary().json["game"]["passcheck"] is True

    # query-assertion-exempt: additive display contract; the summary's cost is pinned by the route tests
    def test_row_carries_additive_fan_display_names(self):
        from django.utils.translation import override

        from gamedays.models import TeamCategory
        from gamedays.tests.setup_factories.factories import ClubFactory

        club = ClubFactory(name="SV BVB 49 e.V.", display_name="Lichtenberg Lions")
        home_team = Gameresult.objects.get(gameinfo=self.game, isHome=True).team
        home_team.club = club
        home_team.display_name = "Lichtenberg Lions"
        home_team.category = TeamCategory.ADULTS
        home_team.save()
        away_team = Gameresult.objects.get(gameinfo=self.game, isHome=False).team
        away_team.display_name = "Nürnberg Renegades"
        away_team.category = TeamCategory.ADULTS
        away_team.save()

        game = self._summary().json["game"]
        assert game["home"] == home_team.description
        assert game["away"] == away_team.description
        with override("de"):
            game = self._summary().json["game"]
            assert game["home_display"] == "Lichtenberg Lions"
            assert game["away_display"] == "Nürnberg Renegades"

    # query-assertion-exempt: additive display fallback outcome, not a query budget
    def test_row_display_names_are_null_when_the_game_has_no_results(self):
        Gameresult.objects.filter(gameinfo=self.game).delete()

        game = self._summary().json["game"]

        assert game["home_display"] is None
        assert game["away_display"] is None

    # query-assertion-exempt: pre-existing test in a file touched for additive display names
    def test_a_finished_game_is_answered(self):
        """The deep link is for after the game: a finished game must not 404."""

        self.game.status = "beendet"
        self.game.save(update_fields=["status"])
        Gameresult.objects.filter(gameinfo=self.game, isHome=True).update(fh=7, sh=6)

        response = self._summary()

        assert response.status_code == HTTPStatus.OK
        assert response.json["game"]["status"] == "beendet"
        assert response.json["game"]["points_home"] == 13

    def test_unknown_game_is_a_404(self):
        response = self._summary(game_id=999_999)

        assert response.status_code == HTTPStatus.NOT_FOUND

    def test_requires_a_login(self):
        response = self.app.get(
            reverse(SUMMARY_URL, kwargs={"pk": self.game.pk}),
            expect_errors=True,
        )

        assert response.status_code in (
            HTTPStatus.UNAUTHORIZED,
            HTTPStatus.FORBIDDEN,
        )
