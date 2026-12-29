"""Odd team counts schedule floor(n/2) games per round (#3490)."""

import datetime

import pytest
from django.contrib.auth.models import User

from gamedays.models import Gameday, League, Season, Team
from gameday_designer.service.swiss_tournament_service import SwissTournamentService


@pytest.mark.django_db
class TestSwissOddTeamRoundTimes:
    # query-assertion-exempt: setup timing regression; query shape is pinned by Swiss service tests
    def test_seven_teams_three_fields_spaces_rounds_one_slot_apart(self):
        season = Season.objects.create(name="2026")
        league = League.objects.create(name="Swiss")
        author = User.objects.create(username="odd-author")
        gameday = Gameday.objects.create(
            name="Odd Swiss",
            season=season,
            league=league,
            date=datetime.date.today(),
            start=datetime.time(9, 0),
            format="swiss",
            author=author,
        )
        teams = [
            Team.objects.create(name=f"T{i}", description=f"T{i}", location="City")
            for i in range(7)
        ]

        config = SwissTournamentService(gameday).setup(
            seed_team_ids=[team.pk for team in teams],
            rounds=4,
            fields=3,
            game_duration=30,
        )

        assert config["roundStartTimes"] == {
            "1": "09:00",
            "2": "09:40",
            "3": "10:20",
            "4": "11:00",
        }
