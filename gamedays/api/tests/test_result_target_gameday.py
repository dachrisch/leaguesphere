"""Designer result writes target a real game on the named gameday (#3485)."""

import datetime

import pytest
from django.contrib.auth.models import User
from rest_framework.test import APIClient

from gamedays.models import Gameday, Gameinfo, Gameresult, League, Season, Team


def _gameday(name):
    season = Season.objects.create(name=f"2026-{name}")
    league = League.objects.create(name=f"League {name}")
    author = User.objects.create_user(username=f"author-{name}", password="x")
    return Gameday.objects.create(
        name=name,
        season=season,
        league=league,
        date=datetime.date(2026, 4, 1),
        start=datetime.time(10, 0),
        status=Gameday.STATUS_PUBLISHED,
        author=author,
    )


def _game(gameday, node_id, scoring=0):
    home = Team.objects.create(name=f"Home {node_id}", description="H")
    away = Team.objects.create(name=f"Away {node_id}", description="A")
    officials = Team.objects.create(name=f"Off {node_id}", description="O")
    game = Gameinfo.objects.create(
        gameday=gameday,
        scheduled=datetime.time(10, 0),
        field=1,
        stage="Vorrunde",
        standing="Spiel 1",
        officials=officials,
        status=Gameinfo.STATUS_PUBLISHED,
        designer_node_id=node_id,
    )
    Gameresult.objects.create(gameinfo=game, team=home, isHome=True, fh=scoring)
    Gameresult.objects.create(gameinfo=game, team=away, isHome=False, fh=scoring)
    return game


def _client(gameday):
    client = APIClient()
    client.force_authenticate(gameday.author)
    return client


@pytest.mark.django_db
class TestResultTargetGameday:
    # query-assertion-exempt: public read payload test; query shape is covered by the etag freshness suite
    def test_games_list_exposes_designer_node_id(self):
        gameday = _gameday("list")
        _game(gameday, "game-abc")

        response = _client(gameday).get(f"/api/gamedays/{gameday.pk}/games/")

        assert response.status_code == 200
        assert response.data[0]["designer_node_id"] == "game-abc"

    # query-assertion-exempt: result write integration; transaction/query shape is pinned by result-edit tests
    def test_result_patch_accepts_matching_gameday(self):
        gameday = _gameday("match")
        game = _game(gameday, "game-match")

        response = _client(gameday).patch(
            f"/api/gamedays/gameinfo/{game.pk}/result/",
            {
                "gameday": gameday.pk,
                "halftime_score": {"home": 1, "away": 0},
                "final_score": {"home": 2, "away": 0},
            },
            format="json",
        )

        assert response.status_code == 200
        game.refresh_from_db()
        assert game.status == Gameinfo.STATUS_COMPLETED

    # query-assertion-exempt: refusal path integration; result rows are asserted unchanged below
    def test_result_patch_rejects_other_gameday(self):
        gameday = _gameday("own")
        other = _gameday("other")
        game = _game(gameday, "game-other")

        response = _client(gameday).patch(
            f"/api/gamedays/gameinfo/{game.pk}/result/",
            {
                "gameday": other.pk,
                "final_score": {"home": 9, "away": 0},
            },
            format="json",
        )

        assert response.status_code == 400
        assert "gameday" in response.data
        assert not Gameresult.objects.filter(gameinfo=game, sh__gt=0).exists()

    # query-assertion-exempt: validation refusal path; request fails before any result write
    def test_result_patch_rejects_invalid_gameday_value(self):
        gameday = _gameday("invalid")
        game = _game(gameday, "game-invalid")

        response = _client(gameday).patch(
            f"/api/gamedays/gameinfo/{game.pk}/result/",
            {"gameday": "not-a-number", "final_score": {"home": 1, "away": 0}},
            format="json",
        )

        assert response.status_code == 400
        assert "gameday" in response.data
