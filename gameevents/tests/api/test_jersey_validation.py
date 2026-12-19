"""Jersey writes are checked against the confirmed passcheck selection (#3199).

Both write paths are covered: the canonical envelope endpoint
``POST /api/game/<id>/events`` and the legacy body it also accepts (the
legacy ``POST /api/gamelog/<id>`` view shares the rule). The rule is
per team: only a team with a ``PasscheckVerification`` on the gameday is
checked, and only against its ``PlayerlistGameday`` snapshot -- the jersey
worn on gameday, never the season roster number.
"""

import pytest

from gameevents.models import GameEvent
from gameevents.tests.api.support import (
    legacy_body,
    login,
    make_game,
    post_events,
    post_legacy,
    sub_id,
)
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from passcheck.models import PasscheckVerification
from roster.tests.setup_factories.factories_roster import (
    PlayerlistFactory,
    PlayerlistGamedayFactory,
)


def add_player(team, gameday, jersey, *, roster_jersey=None, joined_on=None):
    """A player on the gameday snapshot with a gameday jersey."""

    playerlist = PlayerlistFactory(
        team=team,
        player__person__first_name="Test",
        player__person__last_name=f"Spieler{jersey}",
        jersey_number=roster_jersey if roster_jersey is not None else jersey,
        joined_on=joined_on if joined_on is not None else gameday.date,
    )
    return PlayerlistGamedayFactory(
        playerlist=playerlist,
        gameday=gameday,
        gameday_jersey=jersey,
    )


def verify(team, gameday, user, official_name="Test Official"):
    return PasscheckVerification.objects.create(
        gameday=gameday, team=team, user=user, official_name=official_name
    )


def envelope(*, player=7, side="home", type_="score", code="touchdown", payload=None):
    return {
        "type": type_,
        "code": code,
        "side": side,
        "player": player,
        "period": 1,
        "payload": payload or {},
    }


def events_body(*events, client_id=None):
    return {"events": list(events), "client_id": client_id or sub_id(1)}


# --------------------------------------------------------------------------
# canonical endpoint
# --------------------------------------------------------------------------


@pytest.mark.django_db
def test_out_of_selection_jersey_is_refused_and_writes_nothing(
    client, django_assert_num_queries
):
    game, home, _away = make_game("jersey-refused")
    user = login(client)
    verify(home, game.gameday, user)
    add_player(home, game.gameday, 7)

    pin_request_path_caches()
    with django_assert_num_queries(17):
        response = post_events(client, game, events_body(envelope(player=99)))

    assert response.status_code == 400
    assert response.json()["detail"]
    assert GameEvent.objects.filter(game=game).count() == 0


@pytest.mark.django_db
def test_selected_jersey_is_written(client, django_assert_num_queries):
    game, home, _away = make_game("jersey-accepted")
    user = login(client)
    add_player(home, game.gameday, 7)

    pin_request_path_caches()
    with django_assert_num_queries(61):
        response = post_events(client, game, events_body(envelope(player=7)))

    assert response.status_code == 201
    assert GameEvent.objects.filter(game=game, player=7).exists()


@pytest.mark.django_db
def test_no_passcheck_keeps_free_numeric_entry(client, django_assert_num_queries):
    game, _home, _away = make_game("jersey-no-passcheck")
    user = login(client)

    pin_request_path_caches()
    with django_assert_num_queries(61):
        response = post_events(client, game, events_body(envelope(player=99)))

    assert response.status_code == 201


@pytest.mark.django_db
def test_only_the_verified_team_is_checked(client, django_assert_num_queries):
    game, home, away = make_game("jersey-one-side")
    user = login(client)
    verify(home, game.gameday, user)  # only the home team was checked
    add_player(home, game.gameday, 7)

    pin_request_path_caches()
    with django_assert_num_queries(61):
        response = post_events(
            client, game, events_body(envelope(player=99, side="away"))
        )

    assert response.status_code == 201


@pytest.mark.django_db
def test_the_gameday_jersey_is_authoritative_not_the_roster_jersey(
    client, django_assert_num_queries
):
    game, home, _away = make_game("jersey-snapshot")
    user = login(client)
    verify(home, game.gameday, user)
    # Season roster #7, but he wears #5 on gameday.
    add_player(home, game.gameday, 5, roster_jersey=7)

    pin_request_path_caches()
    with django_assert_num_queries(17):
        refused = post_events(client, game, events_body(envelope(player=7)))
    pin_request_path_caches()
    with django_assert_num_queries(63):
        accepted = post_events(
            client, game, events_body(envelope(player=5), client_id=sub_id(2))
        )

    assert refused.status_code == 400
    assert accepted.status_code == 201


@pytest.mark.django_db
def test_duplicate_gameday_jersey_is_ambiguous_and_refused(
    client, django_assert_num_queries
):
    game, home, _away = make_game("jersey-duplicate")
    user = login(client)
    verify(home, game.gameday, user)
    add_player(home, game.gameday, 7, roster_jersey=7)
    add_player(home, game.gameday, 7, roster_jersey=8)

    pin_request_path_caches()
    with django_assert_num_queries(17):
        response = post_events(client, game, events_body(envelope(player=7)))

    assert response.status_code == 400
    assert response.json()["detail"]


@pytest.mark.django_db
def test_duplicate_elsewhere_does_not_block_an_unambiguous_jersey(
    client, django_assert_num_queries
):
    game, home, _away = make_game("jersey-duplicate-other")
    user = login(client)
    verify(home, game.gameday, user)
    add_player(home, game.gameday, 7)
    add_player(home, gameday=game.gameday, jersey=8, roster_jersey=8)
    add_player(home, gameday=game.gameday, jersey=8, roster_jersey=9)

    pin_request_path_caches()
    with django_assert_num_queries(63):
        response = post_events(client, game, events_body(envelope(player=7)))

    assert response.status_code == 201


@pytest.mark.django_db
def test_event_without_a_jersey_is_still_written(client, django_assert_num_queries):
    game, home, _away = make_game("jersey-none")
    user = login(client)
    verify(home, game.gameday, user)
    add_player(home, game.gameday, 7)

    pin_request_path_caches()
    with django_assert_num_queries(60):
        response = post_events(
            client,
            game,
            events_body(envelope(player=None, code="touchdown")),
        )

    assert response.status_code == 201


@pytest.mark.django_db
def test_quarterback_payload_is_checked_against_the_event_side(
    client, django_assert_num_queries
):
    game, home, _away = make_game("jersey-qb")
    user = login(client)
    verify(home, game.gameday, user)
    add_player(home, game.gameday, 7)

    pin_request_path_caches()
    with django_assert_num_queries(17):
        refused = post_events(
            client,
            game,
            events_body(
                envelope(player=7, type_="play", code="pass", payload={"qb": 99})
            ),
        )

    assert refused.status_code == 400
    assert refused.json()["detail"]


@pytest.mark.django_db
def test_defender_payload_is_checked_against_the_other_side(
    client, django_assert_num_queries
):
    game, home, away = make_game("jersey-defense")
    user = login(client)
    verify(home, game.gameday, user)
    verify(away, game.gameday, user)
    add_player(home, game.gameday, 7)
    add_player(away, game.gameday, 11)

    pin_request_path_caches()
    with django_assert_num_queries(17):
        refused = post_events(
            client,
            game,
            events_body(
                envelope(
                    player=7,
                    type_="play",
                    code="pass",
                    payload={"defense": {"player": 12}},
                )
            ),
        )

    assert refused.status_code == 400
    assert refused.json()["detail"]


# --------------------------------------------------------------------------
# legacy write path
# --------------------------------------------------------------------------


def post_legacy_entry(client, game, team, entry):
    return post_legacy(
        client,
        game,
        legacy_body(game, team, [entry], client_id=sub_id(3)),
    )


@pytest.mark.django_db
def test_legacy_write_is_checked_too(client, django_assert_num_queries):
    game, home, _away = make_game("jersey-legacy")
    user = login(client)
    verify(home, game.gameday, user)
    add_player(home, game.gameday, 7)

    pin_request_path_caches()
    with django_assert_num_queries(17):
        refused = post_legacy_entry(
            client, game, home, {"name": "Touchdown", "player": 99}
        )
    pin_request_path_caches()
    with django_assert_num_queries(63):
        accepted = post_legacy_entry(
            client, game, home, {"name": "Touchdown", "player": 7}
        )

    assert refused.status_code == 400
    assert refused.json()["detail"]
    assert accepted.status_code == 201


@pytest.mark.django_db
def test_legacy_write_without_passcheck_is_unchanged(client, django_assert_num_queries):
    game, home, _away = make_game("jersey-legacy-free")
    user = login(client)

    pin_request_path_caches()
    with django_assert_num_queries(60):
        response = post_legacy_entry(
            client, game, home, {"name": "Touchdown", "player": 99}
        )

    assert response.status_code == 201


@pytest.mark.django_db
def test_marker_entry_without_team_is_not_checked(client, django_assert_num_queries):
    game, home, _away = make_game("jersey-legacy-marker")
    user = login(client)
    verify(home, game.gameday, user)

    pin_request_path_caches()
    with django_assert_num_queries(59):
        response = post_legacy_entry(
            client, game, home, {"name": "2. Halbzeit gestartet", "player": None}
        )

    assert response.status_code == 201
