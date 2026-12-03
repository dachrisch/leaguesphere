"""Characterization of the game-progress serializers (Phase 8, C1).

The OpenAPI schema now describes these serializers, so their computed fields
have pinning tests: the schema hints must not change what the dashboard gets.
"""

from types import SimpleNamespace

from journey.api.progress_serializers import (
    GamedayProgressSerializer,
    GameinfoProgressSerializer,
)


class _Related:
    def __init__(self, *rows):
        self._rows = rows

    def all(self):
        return list(self._rows)


def _gameinfo(*results):
    return SimpleNamespace(gameresult_set=_Related(*results))


def test_gameresult_is_the_home_result():
    home = SimpleNamespace(isHome=True, pk=1)
    away = SimpleNamespace(isHome=False, pk=2)

    data = GameinfoProgressSerializer().get_gameresult(_gameinfo(away, home))

    assert data == {"fh": None, "sh": None, "pa": None}


def test_gameresult_is_none_without_a_home_result():
    away = SimpleNamespace(isHome=False, pk=2)

    assert GameinfoProgressSerializer().get_gameresult(_gameinfo(away)) is None
    assert GameinfoProgressSerializer().get_gameresult(_gameinfo()) is None


def _gameday(status, *games):
    return SimpleNamespace(status=status, gameinfo_set=_Related(*games))


def _completed():
    return SimpleNamespace(status="beendet")


def _scheduled():
    return SimpleNamespace(status="scheduled")


def test_computed_status_is_none_when_the_gameday_has_a_status():
    assert (
        GamedayProgressSerializer().get_computed_status(_gameday("published")) is None
    )
    assert GamedayProgressSerializer().get_computed_status(_gameday("")) == "PUBLISHED"


def test_computed_status_falls_back_to_the_games():
    serializer = GamedayProgressSerializer()

    assert serializer.get_computed_status(_gameday(None)) == "PUBLISHED"
    assert serializer.get_computed_status(
        _gameday(None, _completed(), _completed())
    ) == ("COMPLETED")
    assert serializer.get_computed_status(
        _gameday(None, _completed(), _scheduled())
    ) == ("PUBLISHED")
