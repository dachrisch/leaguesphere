"""The append endpoint answers with fixed details, never the exception text.

``InvalidEnvelope`` messages are internal (they name ORM rows, ids and payload
fields). The API maps their stable reason to a constant, so a regression here
would leak the message to the scorecard (CodeQL py/stack-trace-exposure).
"""

import pytest

from gameevents.service.projector import InvalidEnvelope
from gameevents.tests.api.support import login, make_game, post_events, sub_id


def envelope():
    return {
        "type": "score",
        "code": "touchdown",
        "side": "home",
        "player": 7,
        "period": 1,
        "payload": {},
    }


@pytest.mark.django_db
# query-assertion-exempt: patched append raises before any write; pins the leak guard, not query shape.
def test_an_internal_envelope_message_never_reaches_the_client(client, monkeypatch):
    game, _home, _away = make_game("leak")
    login(client)

    def broken(*_args, **_kwargs):
        raise InvalidEnvelope("internal detail that must not leak")

    monkeypatch.setattr("gameevents.api.views.append_submission", broken)
    response = post_events(
        client, game, {"events": [envelope()], "client_id": sub_id(1)}
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "the event submission is invalid"
