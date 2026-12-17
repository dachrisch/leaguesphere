"""A rebuild replays the log without re-emitting push milestones (F2.2).

``rebuild_game`` drops the projected rows and re-creates them from the event
log. That is a replay, not a game write: it must not enqueue notifications,
so the outbox count after a rebuild equals the count before it.
"""

import pytest
from django.test import override_settings

from gameevents.service.reconcile import rebuild_game
from gameevents.tests.api.support import login, make_game, post_events, sub_id
from liveticker.models import PushOutbox

TD = {"type": "score", "code": "touchdown", "side": "home", "player": 7, "period": 1}


@pytest.mark.django_db
@override_settings(LIVETICKER_PUSH_ENABLED=True)
def test_a_rebuild_enqueues_no_milestone(client, django_assert_num_queries):
    game, _home, _away = make_game("push-replay")
    login(client)
    # The canonical append path is a real write: it enqueues its touchdown.
    response = post_events(client, game, {"events": [TD], "client_id": sub_id(1)})
    assert response.status_code == 201, response.content
    before = PushOutbox.objects.count()
    assert before == 1

    with django_assert_num_queries(16):
        rebuild_game(game)

    assert PushOutbox.objects.count() == before
