"""Publishes and plays the wiring of the built-in 6-team template (bug 1 of #3423).

Mirrors ``TEMPLATE_F6_2_2`` in ``src/utils/tournamentTemplates.ts``: the
semifinals reference group ranks, the last two games the semifinal results and
the group thirds officiate.
"""

from datetime import date
from itertools import combinations

import pytest
from django.contrib.auth.models import User

from gameday_designer.service.canvas_progression_service import (
    CanvasBracketProgressionService,
)
from gameday_designer.service.canvas_publish_service import CanvasPublishService
from gameday_designer.tests.test_canvas_progression_service import (
    _game_node,
    _stage_node,
)
from gamedays.models import (
    Gameday,
    GamedayDesignerState,
    Gameinfo,
    League,
    Season,
)

GROUP_A = "Group Stage A"
GROUP_B = "Group Stage B"
# Strongest first within each group; A1 and B1 stay unbeaten in their group.
STRENGTH = ["A1", "B1", "B2", "A2", "A3", "B3"]


def _rank(place, stage):
    return {"type": "rank", "place": place, "stageId": stage, "stageName": stage}


def _group_games(letter, stage):
    teams = [f"{letter}{n}" for n in (1, 2, 3)]
    return [
        _game_node(
            f"{letter}-{index}",
            stage,
            stage,
            f"{letter} Game {index}",
            homeTeamId=home,
            awayTeamId=away,
            official={
                "type": "static",
                "name": next(t for t in teams if t not in (home, away)),
            },
        )
        for index, (home, away) in enumerate(combinations(teams, 2), start=1)
    ]


def _playoff_game(standing, home, away, official):
    return _game_node(
        standing,
        "Playoffs",
        "Playoffs",
        standing,
        homeTeamDynamic=home,
        awayTeamDynamic=away,
        official=official,
    )


def _six_team_state():
    def outcome(kind, match):
        return {"type": kind, "matchName": match}

    return {
        "nodes": [
            {"id": "field", "type": "field", "data": {"order": 0}},
            _stage_node(GROUP_A, "field", GROUP_A),
            _stage_node(GROUP_B, "field", GROUP_B),
            _stage_node("Playoffs", "field", "Playoffs", "final"),
            *_group_games("A", GROUP_A),
            *_group_games("B", GROUP_B),
            _playoff_game(
                "SF1", _rank(1, GROUP_A), _rank(2, GROUP_B), _rank(3, GROUP_A)
            ),
            _playoff_game(
                "SF2", _rank(1, GROUP_B), _rank(2, GROUP_A), _rank(3, GROUP_B)
            ),
            _playoff_game(
                "3rd Place",
                outcome("loser", "SF1"),
                outcome("loser", "SF2"),
                _rank(3, GROUP_A),
            ),
            _playoff_game(
                "Final",
                outcome("winner", "SF1"),
                outcome("winner", "SF2"),
                _rank(3, GROUP_B),
            ),
        ],
        "edges": [],
        "globalTeams": [{"id": label, "label": label} for label in STRENGTH],
    }


def _teams(game):
    results = {r.isHome: r for r in game.gameresult_set.select_related("team")}
    return results[True], results[False]


def _play(gameday, standing, away_points=13):
    game = Gameinfo.objects.get(gameday=gameday, standing=standing)
    home, away = _teams(game)
    home_wins = STRENGTH.index(home.team.name) < STRENGTH.index(away.team.name)
    home_points = 20 if home_wins else 6
    for result, points, against in (
        (home, home_points, away_points),
        (away, away_points, home_points),
    ):
        result.fh, result.sh, result.pa = points, 0, against
        result.save()
    game.status = Gameinfo.STATUS_COMPLETED
    game.save()
    CanvasBracketProgressionService(game).apply()


@pytest.mark.django_db
def test_six_team_template_plays_out_without_a_team_meeting_itself(
    django_assert_num_queries,
):
    gameday = Gameday.objects.create(
        name="Built-in template",
        season=Season.objects.create(name="2026"),
        league=League.objects.create(name="League"),
        date=date(2026, 5, 1),
        start="10:00",
        author=User.objects.create_user(username="organizer", password="pw"),
    )
    GamedayDesignerState.objects.create(gameday=gameday, state_data=_six_team_state())
    CanvasPublishService(gameday).apply()

    for standing in [f"{g} Game {n}" for g in "AB" for n in (1, 2, 3)]:
        _play(gameday, standing)
    for standing in ("SF1", "SF2", "3rd Place", "Final"):
        _play(gameday, standing)

    with django_assert_num_queries(3):
        games = {
            game.standing: (
                *sorted(
                    game.gameresult_set.all(), key=lambda r: r.isHome, reverse=True
                ),
                game.officials,
            )
            for game in Gameinfo.objects.filter(gameday=gameday)
            .select_related("officials")
            .prefetch_related("gameresult_set__team")
        }

    # result.team is prefetched above, so naming the teams costs no query.
    with django_assert_num_queries(0):
        names = {
            standing: (home.team.name, away.team.name, official.name)
            for standing, (home, away, official) in games.items()
        }

    assert len(names) == 10
    assert all(len(set(teams)) == 3 for teams in names.values())
    assert names["SF1"] == ("A1", "B2", "A3")
    assert names["SF2"] == ("B1", "A2", "B3")
    assert names["3rd Place"] == ("B2", "A2", "A3")
    assert names["Final"] == ("A1", "B1", "B3")
