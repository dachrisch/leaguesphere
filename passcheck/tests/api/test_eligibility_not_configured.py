"""A league without a usable eligibility rule says so, instead of a 404 (#3391)."""

import pytest
from django.contrib.auth.models import User
from django.urls import reverse
from rest_framework.test import APIClient

from gamedays.models import Gameday
from gamedays.tests.setup_factories.db_setup import DBSetup
from passcheck.api.urls import API_PASSCHECK_SERVICE_PLAYERS
from passcheck.models import EligibilityRule

pytestmark = pytest.mark.django_db


@pytest.fixture
def roster():
    gameday = Gameday.objects.get(pk=DBSetup().g62_status_empty().pk)
    team = gameday.gameinfo_set.first().officials
    api = APIClient()
    api.force_authenticate(User.objects.create_superuser("staff"))
    url = reverse(
        API_PASSCHECK_SERVICE_PLAYERS, kwargs={"pk": team.pk, "gameday": gameday.pk}
    )
    return api, url, gameday.league


def _rule(league):
    rule = EligibilityRule.objects.create(
        league=league, max_gamedays=9, minimum_player_strength=0
    )
    rule.eligible_in.add(league)


def test_one_rule_answers_with_the_roster(roster):
    api, url, league = roster
    _rule(league)
    assert api.get(url).status_code == 200


@pytest.mark.parametrize("rules", [0, 2])
def test_no_or_two_rules_name_the_league(roster, rules):
    api, url, league = roster
    for _ in range(rules):
        _rule(league)
    response = api.get(url)
    assert response.status_code == 409
    assert league.name in response.json()["detail"]


def test_a_name_longer_than_the_column_is_a_400(roster):
    api, url, _league = roster
    body = {"official_name": "x" * 101, "note": "", "roster": []}
    response = api.put(url, body, format="json")
    assert response.status_code == 400
    assert "official_name" in response.json()
