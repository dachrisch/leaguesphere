"""Rows a Moodle-only referee records carry ``official``, never an author (R3-4).

The referee travels as ``ActingOfficial`` in the writers' ``author`` argument;
the event store and the rows it projects keep ``official_id`` and leave the
``User`` FK empty, on append, on replay and on a rebuild. The other branches of
the touched functions are pinned here too (a changed function is covered
whole).
"""

from types import SimpleNamespace

import pytest
from django.utils import timezone

from gameevents.models import GameEvent
from gameevents.service import reconcile
from gameevents.service.append import (
    AuthorResolver,
    _write_rows,
    append_submission,
    values_from_rows,
)
from gameevents.service.projector import (
    GameEventValue,
    GameStateValue,
    InvalidEnvelope,
    Projection,
    TeamLogRow,
)
from gameevents.service.reconcile import RebuildError, rebuild_game
from gameevents.tests.api.support import make_game
from gamedays.models import Gameresult, TeamLog
from gamedays.service.recorder import ActingOfficial, official_id_of
from gamedays.tests.setup_factories.factories import TeamFactory, UserFactory
from officials.models import Official


def touchdown(client_id="c-1"):
    return [GameEventValue(type="score", code="touchdown", side="home", player=7)]


@pytest.fixture
def referee(db):
    return Official.objects.create(first_name="R", last_name="Ef", team=TeamFactory())


@pytest.mark.django_db
def test_an_appended_referee_event_and_its_rows_name_the_official(
    referee, django_assert_num_queries, settings
):
    # The count below includes the push outbox row of the touchdown, which
    # only the enabled receiver writes.
    settings.LIVETICKER_PUSH_ENABLED = True
    game, _home, _away = make_game("referee-append")
    # 43 + 4 for F2.2: the touchdown-sequence diff around the write (2) and
    # the push outbox row this touchdown enqueues (game lookup + insert).
    with django_assert_num_queries(47):
        append_submission(
            game,
            touchdown(),
            client_id="c-1",
            source=GameEvent.Source.V2,
            write_rows=True,
            author=ActingOfficial(referee.pk),
        )
    event = GameEvent.objects.get(game=game)
    assert (event.author_id, event.official_id) == (None, referee.pk)
    rows = list(TeamLog.objects.filter(gameinfo=game))
    assert rows and {(r.author_id, r.official_id) for r in rows} == {(None, referee.pk)}
    # a replay carries the official to the projector
    with django_assert_num_queries(0):
        (value,) = values_from_rows([event])
    assert (value.author_id, value.official_id) == (None, referee.pk)


@pytest.mark.django_db
def test_a_rebuild_keeps_the_referee_and_a_user_row_its_author(
    referee, django_assert_num_queries
):
    game, _home, _away = make_game("referee-rebuild")
    user = UserFactory()
    for client_id, author in (("c-1", ActingOfficial(referee.pk)), ("c-2", user)):
        append_submission(
            game,
            touchdown(),
            client_id=client_id,
            source=GameEvent.Source.V2,
            write_rows=True,
            author=author,
        )
    with django_assert_num_queries(17):
        rebuild_game(game)
    rows = {(r.author_id, r.official_id) for r in TeamLog.objects.filter(gameinfo=game)}
    assert rows == {(None, referee.pk), (user.pk, None)}


@pytest.mark.django_db
def test_a_rebuild_refuses_a_side_without_a_team(django_assert_num_queries):
    game, _home, _away = make_game("rebuild-no-away")
    append_submission(
        game,
        [GameEventValue(type="score", code="touchdown", side="away", player=7)],
        client_id="c-1",
        source=GameEvent.Source.V2,
        write_rows=True,
        author=UserFactory(),
    )
    Gameresult.objects.filter(gameinfo=game, isHome=False).delete()
    with django_assert_num_queries(10):
        with pytest.raises(RebuildError):
            rebuild_game(game)


@pytest.mark.django_db
def test_a_rebuild_links_only_rows_of_known_events(
    monkeypatch, django_assert_num_queries
):
    # rows without a source event, or with one the log does not hold, are
    # written but linked to nothing
    game, _home, _away = make_game("rebuild-relink")
    user = UserFactory()
    append_submission(
        game,
        touchdown(),
        client_id="c-1",
        source=GameEvent.Source.V2,
        write_rows=True,
        author=user,
    )
    state = GameStateValue()

    def replay(rows):
        return lambda events: SimpleNamespace(rows_by_sequence={1: rows}, state=state)

    for rows in (
        [TeamLogRow(event="Touchdown", side="home", sequence=1, author_id=user.pk)],
        [
            TeamLogRow(
                event="Touchdown",
                side="home",
                sequence=1,
                author_id=user.pk,
                source_seq=99,
            )
        ],
    ):
        monkeypatch.setattr(reconcile, "_replay", replay(rows))
        with django_assert_num_queries(15):
            result = rebuild_game(game)
        assert result.rows_written == 1
        assert GameEvent.objects.get(game=game).team_log_id is None


@pytest.mark.django_db
def test_row_writes_refuse_a_missing_side_and_skip_unlinked_rows(
    django_assert_num_queries,
):
    game, _home, _away = make_game("write-rows")
    authors = AuthorResolver(game)
    user = UserFactory()
    unlinked = Projection(
        state=GameStateValue(),
        rows=[TeamLogRow(event="Spiel gestartet", sequence=0, author_id=user.pk)],
    )
    with django_assert_num_queries(3):
        assert _write_rows(game, unlinked, authors) == {}
    Gameresult.objects.filter(gameinfo=game, isHome=True).delete()
    missing = Projection(
        state=GameStateValue(),
        rows=[TeamLogRow(event="Touchdown", side="home", author_id=user.pk)],
    )
    with django_assert_num_queries(1):
        with pytest.raises(InvalidEnvelope):
            _write_rows(game, missing, authors)


@pytest.mark.django_db
def test_a_replay_refuses_an_undo_of_another_games_event(django_assert_num_queries):
    game, _home, _away = make_game("undo-elsewhere")
    other, _h, _a = make_game("undo-elsewhere-other")
    target = GameEvent.objects.create(
        game=other, seq=1, client_id="t", type="score", client_at=timezone.now()
    )
    undo = GameEvent.objects.create(
        game=game,
        seq=1,
        client_id="u",
        type="correction",
        undo_of=target,
        client_at=timezone.now(),
    )
    with django_assert_num_queries(0):
        with pytest.raises(InvalidEnvelope):
            values_from_rows([undo])


@pytest.mark.query_assertion_exempt("pure value helpers, no database")
def test_the_recorder_helpers():
    assert official_id_of(ActingOfficial(5)) == 5
    assert official_id_of(None) is None
    assert ActingOfficial(5).get_username() == ""
    assert ActingOfficial(5).pk is None
