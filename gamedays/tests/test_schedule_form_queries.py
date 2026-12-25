"""The schedule form costs the same for one game as for a whole gameday."""

from django.contrib.auth.models import User
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.db import connection
from django.urls import reverse

from gamedays.forms import GameinfoForm
from gamedays.models import Gameinfo, Gameresult
from gamedays.tests.setup_factories.db_setup import DBSetup
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches


class ScheduleFormQueriesTest(TestCase):
    def setUp(self):
        self.gameday = DBSetup().g62_status_empty()
        self.client.force_login(User.objects.create_superuser("staff"))
        self.url = reverse(
            "league-gameday-gameinfos-update", kwargs={"pk": self.gameday.pk}
        )

    def _get(self):
        pin_request_path_caches()
        return self.client.get(self.url)

    def test_queries_do_not_grow_with_the_games(self):
        games = list(Gameinfo.objects.filter(gameday=self.gameday).order_by("pk"))
        assert len(games) > 3
        self._get()
        with CaptureQueriesContext(connection) as all_games:
            assert self._get().status_code == 200
        Gameinfo.objects.filter(pk__in=[game.pk for game in games[1:]]).delete()
        with self.assertNumQueries(len(all_games)):
            self._get()

    # query-assertion-exempt: the rendered teams; the count is pinned above
    def test_the_pickers_name_the_selected_teams(self):
        game = Gameinfo.objects.filter(gameday=self.gameday).order_by("pk").first()
        html = self._get().content.decode()
        for result in Gameresult.objects.filter(gameinfo=game):
            option = f'<option value="{result.team_id}" selected>{result.team.name}<'
            assert option in html

    # query-assertion-exempt: a form outside the page loads its own teams
    def test_a_form_without_loaded_teams_still_names_them(self):
        game = Gameinfo.objects.filter(gameday=self.gameday).order_by("pk").first()
        html = str(GameinfoForm(instance=game)["officials"])
        assert f">{game.officials.name}<" in html

    # query-assertion-exempt: a rendering check
    def test_a_game_without_results_has_empty_pickers(self):
        game = Gameinfo.objects.filter(gameday=self.gameday).order_by("pk").first()
        Gameresult.objects.filter(gameinfo=game).delete()
        form = GameinfoForm(instance=game)
        assert form["home"].value() is None
        assert form["away"].value() is None
        assert self._get().status_code == 200

    # query-assertion-exempt: a rendering check
    def test_the_groups_are_listed_in_the_order_of_the_schedule(self):
        games = Gameinfo.objects.filter(gameday=self.gameday).order_by("pk")
        expected = list(dict.fromkeys(games.values_list("standing", flat=True)))
        form = self._get().context["form"].forms[0]
        choices = [value for value, _label in form.fields["standing"].choices]
        assert choices == ["", *expected]
