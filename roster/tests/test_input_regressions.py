"""Roster input found by playing real league workflows (#3391)."""

import pytest
from django.contrib.auth.models import User
from django.test import TestCase

from gamedays.models import Season
from gamedays.tests.setup_factories.factories import TeamFactory
from roster.forms import PlayerlistCreateForm
from roster.models import Player, Playerlist
from roster.tests.setup_factories.factories_roster import PlayerlistFactory

TOO_LONG = "9" * 21


class RosterInputTest(TestCase):
    def setUp(self):
        self.client.force_login(User.objects.create_superuser("staff"))
        self.team = TeamFactory(name="Jersey team")
        self.row = PlayerlistFactory(team=self.team, jersey_number=7)

    def _fields(self, **changes):
        return {
            "team": self.team.pk,
            "jersey_number": "8",
            "first_name": "Jörg",
            "last_name": "Weiß",
            "year_of_birth": "1990",
            "sex": "1",
            "pass_number": "998877",
            **changes,
        }

    def _create(self, **changes):
        return self.client.post("/roster/player/create/", self._fields(**changes))

    def _errors(self, response):
        assert response.status_code == 200
        return response.context["form"].errors

    # query-assertion-exempt: a refused form or a single write, not a page
    def test_a_taken_jersey_number_is_a_form_error(self):
        assert "jersey_number" in self._errors(self._create(jersey_number="7"))
        assert not Player.objects.filter(pass_number="998877").exists()

    # query-assertion-exempt: a refused form or a single write, not a page
    def test_a_number_is_free_again_after_its_player_left(self):
        Playerlist.objects.filter(pk=self.row.pk).update(left_on="2020-01-01")
        assert self._create(jersey_number="7").status_code == 302

    # query-assertion-exempt: a refused form or a single write, not a page
    def test_another_season_may_repeat_a_number(self):
        season = Season.objects.create(name="1999")
        Playerlist.objects.filter(pk=self.row.pk).update(season=season)
        form = PlayerlistCreateForm(
            data=self._fields(jersey_number="7"),
            initial={"user": User.objects.get(username="staff")},
        )
        assert "jersey_number" not in form.errors

    # query-assertion-exempt: a refused form or a single write, not a page
    def test_changing_to_a_taken_number_is_a_form_error(self):
        other = PlayerlistFactory(team=self.team, jersey_number=9)
        url = f"/roster/player/{other.pk}/update/"
        response = self.client.post(url, self._fields(jersey_number="7"))
        assert "jersey_number" in self._errors(response)

    # query-assertion-exempt: a refused form or a single write, not a page
    def test_an_unchanged_number_stays_editable(self):
        url = f"/roster/player/{self.row.pk}/update/"
        response = self.client.post(url, self._fields(jersey_number="7"))
        assert response.status_code == 302

    # query-assertion-exempt: a refused form or a single write, not a page
    def test_a_pass_number_longer_than_the_column_is_a_form_error(self):
        assert "pass_number" in self._errors(self._create(pass_number=TOO_LONG))
        update = f"/roster/player/{self.row.pk}/update/"
        response = self.client.post(
            update, self._fields(jersey_number="7", pass_number=TOO_LONG)
        )
        assert "pass_number" in self._errors(response)
        response = self.client.post(
            f"/roster/player/{self.row.pk}/pass-number/", {"new_number": TOO_LONG}
        )
        assert "new_number" in self._errors(response)

    # query-assertion-exempt: a refused form or a single write, not a page
    def test_the_number_is_compared_within_the_rows_own_season(self):
        season = Season.objects.create(name="1998")
        Playerlist.objects.filter(pk=self.row.pk).update(season=season)
        other = PlayerlistFactory(team=self.team, jersey_number=9, season=season)
        url = f"/roster/player/{other.pk}/update/"
        response = self.client.post(url, self._fields(jersey_number="7"))
        assert "jersey_number" in self._errors(response)

    # query-assertion-exempt: a refused form or a single write, not a page
    def test_a_player_without_a_team_is_a_form_error(self):
        assert "team" in self._errors(self._create(team=""))
