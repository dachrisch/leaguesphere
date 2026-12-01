import pytest

from gameevents.models import GameEvent
from gameevents.service.append import append_submission
from gameevents.service.projector import GameEventValue
from gameevents.tests.api.support import make_game


@pytest.fixture
def v2_game():
    """A game with a home/away Gameresult pair and one canonical event.

    ``is_v2_owned`` is what makes ``record_result_correction`` write; use the
    same ``period/start`` marker the event-store tests use.
    """
    game, home, away = make_game("score-v2")
    append_submission(
        game,
        [
            GameEventValue(
                type=GameEvent.Type.PERIOD,
                code="start",
                period=1,
                client_id="score-fixture",
                payload={},
            )
        ],
        client_id="score-fixture",
        source=GameEvent.Source.V2,
        write_rows=True,
    )
    return game
