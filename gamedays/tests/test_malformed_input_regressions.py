"""Malformed or out-of-range input is refused, not a 500 (#3391)."""

import pytest
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from gamedays.models import Gameday, Gameinfo, Gameresult, Season
from gamedays.tests.setup_factories.db_setup import DBSetup
from gameevents.constants import MAX_EVENT_CODE
from gameevents.models import GameEvent
from gameevents.service.legacy import from_legacy_entries
from gameevents.service.projector import InvalidEnvelope
from gameevents.service.rules import penalty_catalogue


class ScheduleFormTest(TestCase):
    def setUp(self):
        self.gameday = DBSetup().g62_status_empty()
        self.client.force_login(User.objects.create_superuser("staff"))
        self.url = reverse(
            "league-gameday-gameinfos-update", kwargs={"pk": self.gameday.pk}
        )

    def _data(self, **changes):
        """The formset as the page renders it, plus ``changes``."""
        formset = self.client.get(self.url).context["form"]
        data = {
            f"{formset.prefix}-TOTAL_FORMS": formset.total_form_count(),
            f"{formset.prefix}-INITIAL_FORMS": formset.initial_form_count(),
        }
        for form in formset.initial_forms:
            for name in form.fields:
                value = form[name].value()
                value = getattr(value, "pk", value)
                data[form.add_prefix(name)] = "" if value is None else value
        # the finals' teams are not decided yet, the form asks for them
        team = Gameresult.objects.filter(team__isnull=False).first().team_id
        for name in ("home", "away", "officials"):
            for index in range(formset.initial_form_count()):
                key = f"{formset.prefix}-{index}-{name}"
                data[key] = data[key] or team
        for index in range(formset.initial_form_count()):
            data[f"{formset.prefix}-{index}-status"] = Gameinfo.STATUS_PUBLISHED
        for key, value in changes.items():
            index, name = key.split("__")
            data[f"{formset.prefix}-{index[1:]}-{name}"] = value
        return data

    # query-assertion-exempt: a refusal or a single write, not a page
    def test_a_score_out_of_range_is_a_form_error_and_saves_no_game(self):
        for bad in ("99999", "-3"):
            response = self.client.post(
                self.url, self._data(g0__fh_home="12", g1__fh_home=bad)
            )
            assert response.status_code == 200, bad
            assert "fh_home" in response.context["form"].errors[1], bad
        assert not Gameresult.objects.filter(
            gameinfo__gameday=self.gameday, fh=12
        ).exists()

    # query-assertion-exempt: a refusal or a single write, not a page
    def test_scores_are_saved(self):
        response = self.client.post(self.url, self._data(g0__fh_home="12"))
        assert response.status_code == 302
        assert Gameresult.objects.filter(
            gameinfo__gameday=self.gameday, fh=12, isHome=True
        ).exists()


class DeletePageTest(TestCase):
    # query-assertion-exempt: a refusal or a single write, not a page
    def test_opening_a_delete_address_returns_to_the_gameday(self):
        gameday = DBSetup().g62_status_empty()
        self.client.force_login(User.objects.create_superuser("staff"))
        page = reverse("league-gameday-detail", kwargs={"pk": gameday.pk})
        for name in ("league-gameday-delete", "league-gameday-gameinfos-delete"):
            response = self.client.get(reverse(name, kwargs={"pk": gameday.pk}))
            self.assertRedirects(response, page, fetch_redirect_response=False)
        assert Gameinfo.objects.filter(gameday=gameday).exists()


class SeasonCopyTest(TestCase):
    # query-assertion-exempt: a refusal or a single write, not a page
    def test_a_malformed_source_is_a_message(self):
        season = Season.objects.create(name="2027")
        self.client.force_login(User.objects.create_superuser("staff"))
        url = reverse("league-season-league-copy", kwargs={"pk": season.pk})
        for source in ("x", "²", str(season.pk)):
            assert self.client.post(url, {"from_season": source}).status_code == 302


class ApiBodyTest(TestCase):
    def setUp(self):
        self.gameday = DBSetup().g62_status_empty()
        self.game = Gameinfo.objects.filter(gameday=self.gameday).first()
        self.api = APIClient()
        self.api.force_authenticate(User.objects.create_superuser("staff"))

    def _status(self, method, url, body):
        return getattr(self.api, method)(url, body, format="json").status_code

    # query-assertion-exempt: a refusal or a single write, not a page
    def test_a_list_where_an_object_is_expected_is_a_400(self):
        pk, day = self.game.pk, self.gameday.pk
        for method, url in (
            ("put", f"/api/game/{pk}/score"),
            ("put", f"/api/game/{pk}/possession"),
            ("put", f"/api/game/{pk}/halftime"),
            ("delete", f"/api/gamelog/{pk}"),
            ("post", f"/api/gamelog/{pk}"),
            ("put", f"/api/gamedays/{day}/designer-state/"),
            ("post", "/api/designer/teams/"),
            ("post", "/api/designer/teams/bulk/"),
        ):
            assert self._status(method, url, [1]) == 400, url

    # query-assertion-exempt: a refusal or a single write, not a page
    def test_malformed_fields_are_a_400(self):
        pk, day = self.game.pk, self.gameday.pk
        state = f"/api/gamedays/{day}/designer-state/"
        for method, url, body in (
            ("delete", f"/api/gamelog/{pk}", {"sequence": "x"}),
            ("put", f"/api/game/{pk}/possession", {"team": ["x"]}),
            ("put", f"/api/game/{pk}/officials", {"position": "Referee"}),
            ("put", f"/api/game/{pk}/officials", [{"name": "A"}]),
            ("put", state, {"state_data": []}),
            ("put", state, {"state_data": {"nodes": "x"}}),
            ("put", state, {"state_data": {"nodes": [1]}}),
            ("post", "/api/designer/teams/", {"name": "x" * 300}),
            ("post", "/api/designer/teams/", {"name": 5}),
            (
                "post",
                f"/api/gamedays/{day}/games/{pk}/results/",
                {"results": [{"fh": 6, "sh": 0}, {"fh": 0, "sh": 0}]},
            ),
        ):
            assert self._status(method, url, body) == 400, (url, body)

    # query-assertion-exempt: a refusal or a single write, not a page
    def test_possession_in_a_game_without_teams_is_a_400(self):
        Gameresult.objects.filter(gameinfo=self.game).update(team=None)
        url = f"/api/game/{self.game.pk}/possession"
        assert self._status("put", url, {"team": "A1"}) == 400

    # query-assertion-exempt: a refusal or a single write, not a page
    def test_registration_without_an_email(self):
        body = {"username": "new-account", "password": "Lang!2345xy"}
        response = self.api.post("/accounts/auth/register/", body, format="json")
        assert response.status_code == 200
        assert User.objects.get(username="new-account").email == ""


@pytest.mark.django_db
# query-assertion-exempt: a refusal or a single write, not a page
def test_every_penalty_of_the_rule_book_fits_the_event_log():
    column = GameEvent._meta.get_field("code").max_length
    assert column == MAX_EVENT_CODE
    for penalty in penalty_catalogue():
        entry = {"name": "Strafe", "input": penalty["name"]}
        (event,) = from_legacy_entries([entry], side="home", half=1)
        assert len(event.code) <= column


def test_a_penalty_text_longer_than_the_column_is_refused():
    with pytest.raises(InvalidEnvelope):
        from_legacy_entries(
            [{"name": "Strafe", "input": "x" * (MAX_EVENT_CODE + 1)}],
            side="home",
            half=1,
        )


@pytest.mark.django_db
# query-assertion-exempt: a refusal or a single write, not a page
def test_result_card_of_a_gameday_with_a_two_line_address(client):
    gameday = DBSetup().g62_status_empty()
    gameday.status = Gameday.STATUS_PUBLISHED
    gameday.address = "Sportpark Süd\nMusterstraße 1, 50000 Köln"
    gameday.save()
    game = Gameinfo.objects.filter(gameday=gameday).first()
    response = client.get(f"/liveticker/v2/result-card/{game.pk}.png")
    assert response.status_code == 200
    assert response["Content-Type"] == "image/png"
