import pytest

from gamedays.service.score_service import HalfScore, ScoreInputError, split_score


@pytest.mark.parametrize(
    ("half", "entered", "fh", "sh", "expected"),
    [
        (1, 10, 0, 0, HalfScore(10, 0)),
        (1, 10, 0, 7, HalfScore(10, 7)),  # correcting H1 keeps the H2 points
        (2, 20, 10, 0, HalfScore(10, 10)),
        (2, 20, 0, 0, HalfScore(0, 20)),  # only H2 entered
        (2, 15, 10, 10, HalfScore(10, 5)),  # downwards correction
    ],
)
def test_split_score(half, entered, fh, sh, expected):
    assert split_score(half, entered, fh, sh) == expected


@pytest.mark.parametrize("half", [0, 3, None, "1", True])
def test_half_must_be_one_or_two(half):
    with pytest.raises(ScoreInputError):
        split_score(half, 10, 0, 0)


@pytest.mark.parametrize("entered", [-1, 1.5, None, "10", True])
def test_entered_must_be_a_non_negative_integer(entered):
    with pytest.raises(ScoreInputError):
        split_score(1, entered, 0, 0)


def test_second_half_cannot_be_below_the_first_half():
    with pytest.raises(ScoreInputError):
        split_score(2, 7, 10, 0)


def test_nullable_stored_halves_count_as_zero():
    # Gameresult.fh/sh are nullable; the service coerces before split_score.
    assert split_score(2, 20, 0, 0) == HalfScore(0, 20)


from gameevents.models import GameEvent  # noqa: E402
from gamedays.models import Gameresult  # noqa: E402
from gamedays.service.score_service import set_cumulative_score  # noqa: E402


def results(game):
    home = Gameresult.objects.get(gameinfo=game, isHome=True)
    away = Gameresult.objects.get(gameinfo=game, isHome=False)
    return home, away


def correction_payload(game):
    event = (
        GameEvent.objects.filter(game=game, type=GameEvent.Type.CORRECTION)
        .order_by("-seq")
        .first()
    )
    return None if event is None else event.payload


@pytest.mark.django_db
def test_writes_the_halves_and_a_result_correction(v2_game, django_assert_num_queries):
    set_cumulative_score(v2_game, half=1, home=10, away=20, author=None)
    with django_assert_num_queries(23):
        set_cumulative_score(v2_game, half=2, home=20, away=30, author=None)

    home, away = results(v2_game)
    assert (home.fh, home.sh, home.fh + home.sh) == (10, 10, 20)
    assert (away.fh, away.sh, away.fh + away.sh) == (20, 10, 30)
    assert correction_payload(v2_game) == {
        "home": 20,
        "away": 30,
        "before": {"home": 10, "away": 20},
    }


@pytest.mark.django_db
def test_only_the_second_half_means_a_zero_first_half(
    v2_game, django_assert_num_queries
):
    with django_assert_num_queries(23):
        set_cumulative_score(v2_game, half=2, home=20, away=30, author=None)

    home, away = results(v2_game)
    assert (home.fh, home.sh, home.fh + home.sh) == (0, 20, 20)
    assert (away.fh, away.sh, away.fh + away.sh) == (0, 30, 30)


@pytest.mark.django_db
def test_a_legacy_game_only_updates_the_result(client, django_assert_num_queries):
    from gameevents.tests.api.support import make_game

    game, _, _ = make_game("score-legacy")
    Gameresult.objects.filter(gameinfo=game).update(fh=0, sh=0)

    with django_assert_num_queries(8):
        answer = set_cumulative_score(game, half=1, home=7, away=8, author=None)

    assert answer["home"] == 7
    assert answer["away"] == 8
    assert correction_payload(game) is None


@pytest.mark.django_db
def test_incomplete_result_is_a_score_input_error(v2_game, django_assert_num_queries):
    Gameresult.objects.filter(gameinfo=v2_game, isHome=True).delete()

    with django_assert_num_queries(5):
        with pytest.raises(ScoreInputError):
            set_cumulative_score(v2_game, half=1, home=1, away=0, author=None)


@pytest.mark.django_db
def test_a_negative_stored_second_half_does_not_block_the_rule(
    v2_game, django_assert_num_queries
):
    Gameresult.objects.filter(gameinfo=v2_game, isHome=True).update(fh=10, sh=-3)
    Gameresult.objects.filter(gameinfo=v2_game, isHome=False).update(fh=10, sh=-3)

    with django_assert_num_queries(23):
        answer = set_cumulative_score(v2_game, half=2, home=10, away=10, author=None)

    assert answer["fh"] == {"home": 10, "away": 10}
    assert answer["sh"] == {"home": 0, "away": 0}
