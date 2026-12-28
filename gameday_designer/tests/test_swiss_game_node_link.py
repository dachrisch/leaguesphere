"""Generated Swiss games carry the canvas node link (#3485)."""

import datetime

import pytest
from django.contrib.auth.models import User

from gamedays.models import Gameday, Gameinfo, League, Season, Team
from gameday_designer.service.swiss_tournament_service import SwissTournamentService


@pytest.mark.django_db
class TestSwissGameNodeLink:
    # query-assertion-exempt: service integration test; query shape is pinned by Swiss service tests
    def test_generated_swiss_game_links_its_designer_node(self):
        season = Season.objects.create(name="2026")
        league = League.objects.create(name="Swiss")
        author = User.objects.create(username="swiss-author")
        gameday = Gameday.objects.create(
            name="Swiss",
            season=season,
            league=league,
            date=datetime.date.today(),
            start=datetime.time(9, 0),
            format="swiss",
            author=author,
        )
        teams = [
            Team.objects.create(name=f"T{i}", description=f"T{i}", location="City")
            for i in range(4)
        ]
        service = SwissTournamentService(gameday)
        service.setup(
            seed_team_ids=[team.pk for team in teams],
            rounds=2,
            fields=2,
            game_duration=30,
        )
        generated = service.generate_round()

        games = list(
            Gameinfo.objects.filter(pk__in=generated["game_ids"]).order_by("pk")
        )
        assert [game.designer_node_id for game in games] == [
            f"swiss-r1-g{index}" for index in range(1, len(games) + 1)
        ]
