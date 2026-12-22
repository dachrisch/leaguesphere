from unittest.mock import patch

import pytest
from django.core.cache import cache
from rest_framework.reverse import reverse

from gameevents.service.projector import InvalidEnvelope
from gameevents.service.result import NegativeResult
from gameevents.tests.api.support import lock_device, login
from gamedays.constants import API_GAME_SCORE
from gamedays.models import Gameinfo
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches


def put_score(client, game, **body):
    return client.put(
        reverse(API_GAME_SCORE, kwargs={"pk": game.pk}),
        body,
        content_type="application/json",
    )


# `v2_game` comes from gamedays/conftest.py; do not redefine it here.


# Two process-global caches are read on every request: the DB guard's
# liveness probe (10 s TTL) and the maintenance config (30 s TTL). Either one
# expiring adds a query to the request, so the exact budgets below would flip
# (29 vs 30) depending on how long the previous request took. Pin both right
# before every measured request (``pin_request_path_caches``), not once per test.
@pytest.fixture(autouse=True)
def _pin_request_path_caches(db):
    pin_request_path_caches()
    yield
    cache.delete("db_connection_status")


@pytest.mark.django_db
def test_put_score_returns_the_new_total(client, v2_game, django_assert_num_queries):
    login(client)
    # Warm the auth/session reads; the steady-state count is what a write costs.
    put_score(client, v2_game, half=1, home=0, away=0)
    pin_request_path_caches()
    with django_assert_num_queries(29):
        response = put_score(client, v2_game, half=1, home=10, away=20)

    assert response.status_code == 200
    assert response.json()["home"] == 10
    assert response.json()["away"] == 20


@pytest.mark.django_db
def test_second_half_derives_the_delta(client, v2_game, django_assert_num_queries):
    login(client)
    put_score(client, v2_game, half=1, home=10, away=20)
    pin_request_path_caches()
    with django_assert_num_queries(29):
        response = put_score(client, v2_game, half=2, home=20, away=30)

    assert response.json()["fh"] == {"home": 10, "away": 20}
    assert response.json()["sh"] == {"home": 10, "away": 10}
    assert response.json()["home"] == 20
    assert response.json()["away"] == 30


@pytest.mark.django_db
def test_rejects_a_second_half_below_the_first(
    client, v2_game, django_assert_num_queries
):
    login(client)
    put_score(client, v2_game, half=1, home=10, away=20)
    pin_request_path_caches()
    with django_assert_num_queries(10):
        response = put_score(client, v2_game, half=2, home=7, away=20)

    assert response.status_code == 400


@pytest.mark.django_db
def test_rejects_a_finished_game(client, v2_game, django_assert_num_queries):
    login(client)
    Gameinfo.objects.filter(pk=v2_game.pk).update(status=Gameinfo.STATUS_COMPLETED)
    # Warm the auth/session reads before the asserted request.
    put_score(client, v2_game, half=1, home=0, away=0)

    pin_request_path_caches()

    with django_assert_num_queries(3):
        response = put_score(client, v2_game, half=1, home=1, away=0)

    assert response.status_code == 409


@pytest.mark.django_db
def test_rejects_another_device(client, v2_game, django_assert_num_queries):
    login(client)
    lock_device(v2_game, "device-a")
    # Warm the auth/session reads; a second identical conflict is steady state.
    put_score(client, v2_game, half=0, home=0, away=0)

    pin_request_path_caches()

    with django_assert_num_queries(5):
        response = client.put(
            reverse(API_GAME_SCORE, kwargs={"pk": v2_game.pk}),
            {"half": 1, "home": 1, "away": 0},
            content_type="application/json",
            HTTP_X_SCORECARD_DEVICE="device-b",
        )

    assert response.status_code == 409


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("body", "expected_detail"),
    [
        (
            {"half": True, "home": 1, "away": 0},
            "Ergebnis kann nicht gespeichert werden: Halbzeit muss 1 oder 2 sein.",
        ),
        (
            {"half": 3, "home": 1, "away": 0},
            "Ergebnis kann nicht gespeichert werden: Halbzeit muss 1 oder 2 sein.",
        ),
        (
            {"half": 1, "home": -1, "away": 0},
            "Ergebnis kann nicht gespeichert werden: Der Punktestand jedes "
            "Teams muss eine nicht-negative Zahl sein.",
        ),
        (
            {"half": 1, "home": "1", "away": 0},
            "Ergebnis kann nicht gespeichert werden: Der Punktestand jedes "
            "Teams muss eine nicht-negative Zahl sein.",
        ),
        (
            {"home": 1, "away": 0},
            "Ergebnis kann nicht gespeichert werden: Halbzeit muss 1 oder 2 sein.",
        ),
    ],
)
# query-assertion-exempt: one branch costs one more query on MariaDB than SQLite
def test_rejects_invalid_input(client, v2_game, body, expected_detail):
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    login(client)
    with CaptureQueriesContext(connection) as context:
        response = put_score(client, v2_game, **body)
    assert len(context.captured_queries) <= 12

    assert response.status_code == 400
    # A fixed detail, never the ScoreInputError's own text.
    assert response.json()["detail"] == expected_detail


@pytest.mark.django_db
@patch(
    "gamedays.api.game_views.set_cumulative_score",
    side_effect=NegativeResult("negative second half"),
)
# query-assertion-exempt: patched service raises before any write; pins the error detail, not query shape.
def test_negative_result_returns_a_fixed_detail(mock_set_score, client, v2_game):
    login(client)
    response = put_score(client, v2_game, half=1, home=1, away=0)

    assert response.status_code == 400
    assert response.json()["detail"] == (
        "Ergebnis kann nicht gespeichert werden: Der Punktestand jedes Teams "
        "muss eine nicht-negative Zahl sein."
    )


@pytest.mark.django_db
@patch(
    "gamedays.api.game_views.set_cumulative_score",
    side_effect=InvalidEnvelope("event log mismatch"),
)
# query-assertion-exempt: patched service raises before any write; pins the error detail, not query shape.
def test_invalid_envelope_returns_a_fixed_detail(mock_set_score, client, v2_game):
    login(client)
    response = put_score(client, v2_game, half=1, home=1, away=0)

    assert response.status_code == 400
    assert response.json()["detail"] == (
        "Ergebnis kann nicht im Ereignis-Log dieses Spiels gespeichert werden. "
        "Bitte an eine Administration wenden."
    )


@pytest.mark.django_db
def test_the_status_is_not_changed(client, v2_game, django_assert_num_queries):
    login(client)
    before = Gameinfo.objects.get(pk=v2_game.pk).status
    pin_request_path_caches()
    with django_assert_num_queries(29):
        response = put_score(client, v2_game, half=1, home=1, away=0)

    assert response.status_code == 200
    assert Gameinfo.objects.get(pk=v2_game.pk).status == before
