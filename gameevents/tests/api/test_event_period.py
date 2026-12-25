"""The half a submission belongs to, when the client does and does not say it.

The v2 field app sends every play with its half, but a plain possession change
(``{type: possession, code: home, side: home}``) carries none. The endpoint
used to read that as period 1, and the projector took it for the game's half:
after the first change of possession in the second half the liveticker was back
at "1. Halbzeit" (#3423, bug 5).
"""

import pytest

from gameevents.models import GameEvent, GameState
from gameevents.service.append import project_game
from gameevents.service.reconcile import check_games
from gameevents.tests.api.support import login, make_game, post_events, sub_id
from gamedays.models import TeamLog

HALF_TIME = {"type": "period", "code": "half_time"}
POSSESSION = {"type": "possession", "code": "home", "side": "home"}


def touchdown(**extra):
    return {
        "type": "score",
        "code": "touchdown",
        "side": "home",
        "player": 7,
        **extra,
    }


def replayed_period(game):
    """The half the stored log yields; the caller asserts it is one query."""
    return project_game(game).state.period


def send(client, game, n, *events):
    response = post_events(
        client, game, {"events": list(events), "client_id": sub_id(n)}
    )
    assert response.status_code == 201, response.content
    return response.json()["state"]


def periods(game):
    return list(
        GameEvent.objects.filter(game=game)
        .order_by("seq")
        .values_list("code", "period")
    )


@pytest.fixture
def game(client, db):
    game, _home, _away = make_game("event-period")
    login(client)
    return game


def test_a_possession_change_keeps_the_second_half(
    client, game, django_assert_num_queries
):
    send(client, game, 1, HALF_TIME)

    state = send(client, game, 2, POSSESSION)

    assert state["period"] == 2
    assert state["in_possession"] == "home"
    assert GameState.objects.get(game=game).period == 2
    assert periods(game) == [("half_time", 1), ("home", 2)]
    assert [check.drift for check in check_games([game.pk])] == [None]
    with django_assert_num_queries(1):
        assert replayed_period(game) == 2


def test_the_half_is_inherited_inside_one_submission(
    client, game, django_assert_num_queries
):
    state = send(client, game, 1, HALF_TIME, POSSESSION, touchdown())

    assert state["period"] == 2
    assert periods(game) == [("half_time", 1), ("home", 2), ("touchdown", 2)]
    assert TeamLog.objects.get(gameinfo=game, event="Touchdown").half == 2
    with django_assert_num_queries(1):
        assert replayed_period(game) == 2


def test_a_play_without_a_half_is_filed_in_the_running_half(
    client, game, django_assert_num_queries
):
    send(client, game, 1, touchdown())
    send(client, game, 2, HALF_TIME)
    send(client, game, 3, touchdown())

    halves = TeamLog.objects.filter(gameinfo=game, event="Touchdown")
    assert list(halves.order_by("pk").values_list("half", flat=True)) == [1, 2]
    with django_assert_num_queries(1):
        assert replayed_period(game) == 2


def test_undoing_the_half_time_returns_later_events_to_the_first_half(
    client, game, django_assert_num_queries
):
    send(client, game, 1, HALF_TIME)
    undo = {"type": "correction", "code": "undo", "payload": {"undo_of": 1}}
    assert send(client, game, 2, undo)["period"] == 1

    assert send(client, game, 3, POSSESSION)["period"] == 1
    assert periods(game)[-1] == ("home", 1)
    with django_assert_num_queries(1):
        assert replayed_period(game) == 1


def test_a_possession_change_in_overtime_stays_in_overtime(
    client, game, django_assert_num_queries
):
    send(client, game, 1, HALF_TIME, {"type": "period", "code": "overtime"})
    send(client, game, 2, touchdown(period=3))

    assert send(client, game, 3, POSSESSION)["period"] == 3
    with django_assert_num_queries(1):
        assert replayed_period(game) == 3


def test_a_late_first_half_play_does_not_reopen_the_first_half(
    client, game, django_assert_num_queries
):
    """A queued play keeps its own half; the game stays where it is, like
    ``Gameinfo.gameHalftime`` (only undoing the marker goes back)."""
    send(client, game, 1, HALF_TIME)

    state = send(client, game, 2, touchdown(period=1))

    assert state["period"] == 2
    assert state["score_home"] == 6
    assert TeamLog.objects.get(gameinfo=game, event="Touchdown").half == 1
    game.refresh_from_db()
    assert game.gameHalftime is not None
    with django_assert_num_queries(1):
        assert replayed_period(game) == 2


def test_possession_rows_stored_with_the_old_default_do_not_regress(
    client, game, django_assert_num_queries
):
    """A game that was running at the deploy has period 1 on every possession
    row; its replay must still end in the second half."""
    send(client, game, 1, HALF_TIME)
    send(client, game, 2, POSSESSION)
    GameEvent.objects.filter(game=game, code="home").update(period=1)
    GameState.objects.filter(game=game).update(period=1)

    with django_assert_num_queries(1):
        assert replayed_period(game) == 2

    away = {"type": "possession", "code": "away", "side": "away"}
    assert send(client, game, 3, away)["period"] == 2
    assert GameState.objects.get(game=game).period == 2
    assert periods(game)[-1] == ("away", 2)
