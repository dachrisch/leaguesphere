"""Admin pages that failed or grew with real league data (#3391)."""

from django.contrib.auth.models import User
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from gamedays.models import Gameday, Gameinfo, Gameresult
from gamedays.tests.setup_factories.db_setup import DBSetup
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from roster.tests.setup_factories.factories_roster import (
    PlayerlistFactory,
    PlayerlistGamedayFactory,
)


class AdminTest(TestCase):
    def setUp(self):
        self.gameday = DBSetup().g62_status_empty()
        self.client.force_login(User.objects.create_superuser("staff"))

    def _queries(self, url):
        pin_request_path_caches()
        self.client.get(url)
        with CaptureQueriesContext(connection) as queries:
            assert self.client.get(url).status_code == 200, url
        return len(queries)

    # query-assertion-exempt: a rendering check
    def test_delete_confirmation_of_a_season_with_unplayed_games(self):
        Gameresult.objects.update(fh=6, sh=None)
        Gameresult.objects.filter(isHome=False).update(fh=None)
        for name, pk in (
            ("season", self.gameday.season_id),
            ("league", self.gameday.league_id),
            ("gameday", self.gameday.pk),
        ):
            response = self.client.post(
                f"/admin/gamedays/{name}/",
                {"action": "delete_selected", "_selected_action": [pk]},
            )
            assert response.status_code == 200, name

    # query-assertion-exempt: form errors, not a page's query count
    def test_empty_template_and_slot_forms_show_their_errors(self):
        slots = {
            "slots-TOTAL_FORMS": "1",
            "slots-INITIAL_FORMS": "0",
            "slots-0-break_after": "1",
            "slots-0-field": "3",
        }
        for name, data in (
            ("scheduletemplate", slots),
            ("templateslot", {"break_after": "0"}),
        ):
            response = self.client.post(f"/admin/gameday_designer/{name}/add/", data)
            assert response.status_code == 200, name
            assert response.context["errors"], name

    # query-assertion-exempt: form errors, not a page's query count
    def test_a_game_without_officials_shows_the_forms_error(self):
        game = Gameinfo.objects.filter(gameday=self.gameday).first()
        url = f"/admin/gamedays/gameinfo/{game.pk}/change/"
        response = self.client.post(url, {"gameday": self.gameday.pk})
        assert response.status_code == 200
        assert "officials" in response.context["adminform"].form.errors

    def test_add_forms_do_not_query_per_game_or_player(self):
        PlayerlistFactory(jersey_number=1)
        urls = [
            "/admin/gamedays/teamlog/add/",
            "/admin/gamedays/gameofficial/add/",
            "/admin/gamedays/gamesetup/add/",
            "/admin/gamedays/gameresult/add/",
            "/admin/gamedays/playerachievement/add/",
            "/admin/roster/playerlist/add/",
            "/admin/roster/playerlistgameday/add/",
            "/admin/roster/playerlisttransfer/add/",
            "/admin/roster/playerban/add/",
            "/admin/roster/passnumberchangerequest/add/",
            "/admin/roster/playerhistoryentry/add/",
        ]
        before = {url: self._queries(url) for url in urls}
        game = Gameinfo.objects.filter(gameday=self.gameday).first()
        for number in range(2, 7):
            game.pk = None
            game.save()
            PlayerlistFactory(jersey_number=number)
        for url in urls:
            pin_request_path_caches()
            with self.assertNumQueries(before[url]):
                self.client.get(url)

    def test_lists_do_not_query_per_row(self):
        PlayerlistGamedayFactory(gameday=self.gameday, playerlist__jersey_number=1)
        url = "/admin/roster/playerlistgameday/"
        before = self._queries(url)
        for number in range(2, 6):
            PlayerlistGamedayFactory(
                gameday=self.gameday, playerlist__jersey_number=number
            )
        with self.assertNumQueries(before):
            self.client.get(url)


# query-assertion-exempt: no database page
def test_the_score_of_a_result_in_words():
    game = Gameinfo(pk=1, gameday=Gameday(), field=1, scheduled="10:00")
    for halves, score in (((None, None), "-"), ((6, None), "6"), ((6, 7), "13")):
        result = Gameresult(gameinfo=game, fh=halves[0], sh=halves[1])
        assert f"-> {score} /" in str(result)
        assert (result.fh, result.sh) == halves
