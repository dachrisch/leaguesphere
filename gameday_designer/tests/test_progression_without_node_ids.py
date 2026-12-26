"""Brackets published before games carried their canvas node id.

A gameday published before ``Gameinfo.designer_node_id`` existed and played
after it kept "Gewinner Game 1" in its final (gameday 914, 2026-10-04): the
canvas links the games by node id, and the names in its references were stale.
"""

from datetime import date

import pytest
from django.contrib.auth.models import User

from gameday_designer.service.canvas_publish_service import CanvasPublishService
from gameday_designer.tests.test_canvas_progression_service import (
    _game_node,
    _stage_node,
)
from gamedays.models import (
    Gameday,
    GamedayDesignerState,
    Gameinfo,
    Gameresult,
    League,
    Season,
)

pytestmark = [
    pytest.mark.django_db,
    pytest.mark.query_assertion_exempt("plays a bracket; no page's query count"),
]


def _edge(source, handle, target, slot):
    return {
        "id": f"{source}-{target}-{slot}",
        "type": "gameToGame",
        "source": source,
        "sourceHandle": handle,
        "target": target,
        "targetHandle": slot,
    }


def _play(semi_names):
    """Publish, forget the node ids, finish both semi-finals (home wins)."""
    teams = {key: f"Team {key}" for key in "abcd"}
    ref = {"type": "winner", "matchName": "Game 1"}
    nodes = [
        {"id": "field", "type": "field", "data": {"name": "Feld 1", "order": 0}},
        _stage_node("stage", "field", "Finaltag", "final"),
        _game_node(
            "hf1", "stage", "Finaltag", semi_names[0], homeTeamId="a", awayTeamId="b"
        ),
        _game_node(
            "hf2", "stage", "Finaltag", semi_names[1], homeTeamId="c", awayTeamId="d"
        ),
        _game_node(
            "final",
            "stage",
            "Finaltag",
            "Finale",
            homeTeamDynamic=ref,
            awayTeamDynamic={**ref, "matchName": "Game 2"},
        ),
    ]
    gameday = Gameday.objects.create(
        name="Finaltag",
        season=Season.objects.create(name="2026"),
        league=League.objects.create(name="U16"),
        date=date(2026, 10, 4),
        start="10:00",
        author=User.objects.create_user("organiser"),
    )
    GamedayDesignerState.objects.create(
        gameday=gameday,
        state_data={
            "nodes": nodes,
            "edges": [
                _edge("hf1", "winner", "final", "home"),
                _edge("hf2", "winner", "final", "away"),
            ],
            "globalTeams": [{"id": k, "label": name} for k, name in teams.items()],
        },
    )
    CanvasPublishService(gameday).apply()
    Gameinfo.objects.filter(gameday=gameday).update(designer_node_id="")
    for semi in Gameinfo.objects.filter(gameday=gameday, standing__in=semi_names):
        Gameresult.objects.filter(gameinfo=semi).update(fh=0, sh=0)
        Gameresult.objects.filter(gameinfo=semi, isHome=True).update(fh=6)
        semi.status = Gameinfo.STATUS_COMPLETED
        semi.save()
    final = Gameinfo.objects.get(gameday=gameday, standing="Finale")
    results = Gameresult.objects.filter(gameinfo=final).order_by("-isHome")
    return [result.team.name for result in results]


def test_the_final_follows_the_edges_when_the_references_are_stale():
    assert _play(["Halbfinale 1", "Halbfinale 2"]) == ["Team a", "Team c"]


def test_games_that_share_a_name_are_not_guessed():
    assert _play(["Halbfinale", "Halbfinale"]) == ["Gewinner Game 1", "Gewinner Game 2"]
