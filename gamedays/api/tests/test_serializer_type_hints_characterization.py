"""Characterization of the serializer methods that carry schema hints.

The OpenAPI hints are return-type annotations only; these tests pin the values
and cover every branch the hints bring into the changed-function gate
(Phase 8, C1).
"""

from types import SimpleNamespace

from gamedays.api.serializers import GamedayListSerializer, GameinfoSerializer
from gamedays.models import Gameday, GamedayDesignerState, League, Season


class _NoDesignerState:
    @property
    def designer_state(self):
        raise GamedayDesignerState.DoesNotExist


class _WithDesignerState:
    @property
    def designer_state(self):
        return object()


def test_display_fields_use_the_related_names():
    gameday = Gameday(
        season=Season(name="2026/2027"),
        league=League(name="Flag Liga"),
    )
    serializer = GamedayListSerializer()

    assert serializer.get_season_display(gameday) == "2026/2027"
    assert serializer.get_league_display(gameday) == "Flag Liga"


def test_has_designer_state_is_boolean_for_all_three_shapes():
    serializer = GamedayListSerializer()

    assert serializer.get_has_designer_state(_NoDesignerState()) is False
    assert serializer.get_has_designer_state(SimpleNamespace(designer_state=None)) is (
        False
    )
    assert serializer.get_has_designer_state(_WithDesignerState()) is True


def test_score_fields_are_the_home_and_away_totals():
    gameinfo = SimpleNamespace(
        gameresult_set=SimpleNamespace(
            all=lambda: [
                SimpleNamespace(isHome=True, fh=7, sh=6),
                SimpleNamespace(isHome=False, fh=0, sh=8),
            ]
        )
    )
    serializer = GameinfoSerializer()

    assert serializer.get_halftime_score(gameinfo) == {"home": 7, "away": 0}
    assert serializer.get_final_score(gameinfo) == {"home": 13, "away": 8}
