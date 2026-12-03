"""Characterization of the game-results serializers (Phase 8, C1b).

The schema hints added to these computed fields must not change the values; the
placeholder branch of ``get_team_name`` is pinned here with a stub.
"""

from types import SimpleNamespace

from gamedays.serializers.game_results import GameInfoSerializer, GameResultSerializer


def _result(*, team=None, is_home=True, fh=7, sh=6, pa=0):
    return SimpleNamespace(
        id=1,
        team_id=2 if team is not None else None,
        team=team,
        gameinfo_id=3,
        isHome=is_home,
        fh=fh,
        sh=sh,
        pa=pa,
    )


def test_team_name_uses_the_team(monkeypatch):
    monkeypatch.setattr(
        "gamedays.serializers.game_results.GamedayPlaceholderService.resolve_placeholder",
        lambda *args: "should not be used",
    )

    assert (
        GameResultSerializer().get_team_name(_result(team=SimpleNamespace(name="Wall")))
        == "Wall"
    )


def test_team_name_falls_back_to_the_placeholder(monkeypatch):
    monkeypatch.setattr(
        "gamedays.serializers.game_results.GamedayPlaceholderService.resolve_placeholder",
        lambda gameinfo_id, is_home: f"placeholder-{gameinfo_id}-{is_home}",
    )

    assert GameResultSerializer().get_team_name(_result()) == "placeholder-3-True"


def test_results_halftime_and_final_scores(monkeypatch):
    monkeypatch.setattr(
        "gamedays.serializers.game_results.GamedayPlaceholderService.resolve_placeholder",
        lambda *args: "placeholder",
    )
    home = _result(is_home=True, fh=7, sh=6)
    away = _result(is_home=False, fh=0, sh=8)
    gameinfo = SimpleNamespace(gameresult_set=SimpleNamespace(all=lambda: [home, away]))
    serializer = GameInfoSerializer()

    assert [row["team_name"] for row in serializer.get_results(gameinfo)] == [
        "placeholder",
        "placeholder",
    ]
    assert serializer.get_halftime_score(gameinfo) == {"home": 7, "away": 0}
    assert serializer.get_final_score(gameinfo) == {"home": 13, "away": 8}
