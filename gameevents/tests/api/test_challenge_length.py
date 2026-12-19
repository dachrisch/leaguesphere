import pytest

from gameevents.tests.api.support import (
    legacy_body,
    login,
    make_game,
    post_events,
    post_legacy,
)
from gamedays.models import TeamLog
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches


def challenge_body(text):
    return {
        "events": [{"type": "challenge", "side": "home", "payload": {"text": text}}]
    }


def test_teamlog_input_is_wide_enough_for_250_characters():
    # Deterministic on SQLite too: SQLite does not enforce varchar length,
    # so the model field -- not a failed insert -- is the RED here.
    assert TeamLog._meta.get_field("input").max_length >= 250


def test_non_string_challenge_text_is_not_length_checked():
    # The projector ignores a non-string text; the validator must not crash.
    from gameevents.api.serializers import _challenge_text

    assert _challenge_text({"payload": {"text": 123}}) is None
    assert _challenge_text({"payload": {"input": None}}) is None


@pytest.mark.django_db
def test_a_250_character_challenge_is_stored(client, django_assert_num_queries):
    game, _, _ = make_game("challenge-250")
    login(client)

    # A first write warms the session/auth caches; the steady-state count is
    # what a second, identical write costs.
    pin_request_path_caches()
    post_events(client, game, challenge_body("x" * 250))
    # + the game row lock the finished-game check is read under (R3-4):
    # savepoint, SELECT ... FOR UPDATE, release
    # + 2 for the F2.2 milestone diff: every gamelog write reads the live
    #   touchdown sequences before and after write() (a challenge adds none).
    # + 1 for the confirmed-passcheck read of the jersey validation (#3199;
    #   no team is confirmed here, so the snapshot read is skipped).
    with django_assert_num_queries(57):
        response = post_events(client, game, challenge_body("x" * 250))

    assert response.status_code == 201
    row = TeamLog.objects.filter(gameinfo=game, event="Challenge").latest("pk")
    assert len(row.input) == 250


@pytest.mark.django_db
def test_a_251_character_challenge_is_rejected(client, django_assert_num_queries):
    game, _, _ = make_game("challenge-251")
    login(client)

    # Pin the process-global middleware caches: the DB-guard probe (10 s TTL)
    # and the maintenance lookup (30 s TTL) would otherwise add a query when a
    # TTL expires mid-test under CI load.
    pin_request_path_caches()
    with django_assert_num_queries(3):
        response = post_events(client, game, challenge_body("x" * 251))

    assert response.status_code == 400


@pytest.mark.django_db
def test_the_legacy_challenge_entry_has_the_same_limit(
    client, django_assert_num_queries
):
    from rest_framework.exceptions import ValidationError

    from gamedays.api.write_guards import validate_gamelog_payload

    game, home, _ = make_game("challenge-legacy")
    login(client)

    # The 250-character body passes the length guard. It is rejected later as
    # an unknown legacy event (``Challenge`` is a canonical-only event), so the
    # guard is asserted directly here; the envelope path above stores the row.
    validate_gamelog_payload(
        legacy_body(game, home, [{"name": "Challenge", "input": "x" * 250}])
    )

    with pytest.raises(ValidationError):
        validate_gamelog_payload(
            legacy_body(game, home, [{"name": "Challenge", "input": "x" * 251}])
        )

    # Pin the process-global middleware caches: the DB-guard probe (10 s TTL)
    # and the maintenance lookup (30 s TTL) would otherwise add a query when a
    # TTL expires mid-test under CI load.
    pin_request_path_caches()
    with django_assert_num_queries(2):
        too_long = post_legacy(
            client,
            game,
            legacy_body(game, home, [{"name": "Challenge", "input": "x" * 251}]),
        )
    assert too_long.status_code == 400
    assert "at most 250 characters" in too_long.json()["event"]
