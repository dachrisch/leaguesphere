"""Play moves the gameday's lifecycle status (#3423, bug 11)."""

import json
import threading
import unittest
from datetime import timedelta
from unittest.mock import patch

import pytest
from django.db import connection
from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from gamedays.models import Gameday, Gameinfo
from gamedays.service.game_service import GameService
from gamedays.service.gameday_status import advance_gameday_status
from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    GameinfoFactory,
    UserFactory,
)

PLANNED = Gameinfo.STATUS_PUBLISHED
FINISHED = Gameinfo.STATUS_COMPLETED


def gameday_with(status, *games):
    gameday = GamedayFactory(status=status)
    for game_status in games:
        GameinfoFactory(gameday=gameday, status=game_status)
    return gameday


@pytest.mark.django_db
@pytest.mark.parametrize(
    "before, games, started, after, queries",
    [
        # a query each for the gameday and the open games, one for the update
        ("PUBLISHED", ["1. Halbzeit", PLANNED], True, "IN_PROGRESS", 3),
        ("PUBLISHED", [FINISHED, PLANNED], False, "IN_PROGRESS", 3),
        ("PUBLISHED", [FINISHED, FINISHED], False, "COMPLETED", 3),
        ("IN_PROGRESS", [FINISHED, FINISHED], False, "COMPLETED", 3),
        ("IN_PROGRESS", [FINISHED, PLANNED], False, "IN_PROGRESS", 2),
        ("IN_PROGRESS", [FINISHED, "1. Halbzeit"], True, "IN_PROGRESS", 2),
        # a correction does not reopen a finished day, a new game does
        ("COMPLETED", [FINISHED, FINISHED], False, "COMPLETED", 2),
        ("COMPLETED", [FINISHED, PLANNED], False, "COMPLETED", 2),
        ("COMPLETED", [FINISHED, "1. Halbzeit"], True, "IN_PROGRESS", 3),
        # nobody plays a draft: publishing it was forgotten
        ("DRAFT", ["1. Halbzeit", PLANNED], True, "IN_PROGRESS", 3),
        ("DRAFT", [FINISHED, PLANNED], False, "IN_PROGRESS", 3),
        ("DRAFT", [FINISHED, FINISHED], False, "COMPLETED", 3),
    ],
)
def test_the_status_follows_the_games(
    before, games, started, after, queries, django_assert_num_queries
):
    gameday = gameday_with(before, *games)
    updated_at = gameday.updated_at

    with django_assert_num_queries(queries):
        advance_gameday_status(gameday.pk, game_started=started)

    gameday.refresh_from_db()
    assert gameday.status == after
    # the gameday list ETag reads it
    assert (gameday.updated_at > updated_at) is (before != after)


class TestAPlayedDraftIsPublished(TestCase):
    def test_it_gets_a_publication_time(self):
        gameday = gameday_with(Gameday.STATUS_DRAFT, FINISHED, PLANNED)
        Gameday.objects.filter(pk=gameday.pk).update(published_at=None)
        with self.assertNumQueries(3):
            advance_gameday_status(gameday.pk)
        gameday.refresh_from_db()
        assert gameday.published_at is not None

    def test_an_unlocked_gameday_keeps_its_first_one(self):
        gameday = gameday_with(Gameday.STATUS_DRAFT, FINISHED, PLANNED)
        first = timezone.now() - timedelta(days=3)
        Gameday.objects.filter(pk=gameday.pk).update(published_at=first)
        with self.assertNumQueries(3):
            advance_gameday_status(gameday.pk)
        gameday.refresh_from_db()
        assert gameday.published_at == first


class TestResultApiOnADraft(TestCase):
    def patch(self, body):
        gameday = gameday_with(Gameday.STATUS_DRAFT, PLANNED, PLANNED)
        self.client.force_login(UserFactory(is_staff=True))
        game = gameday.gameinfo_set.first()
        response = self.client.patch(
            reverse("api-game-result", kwargs={"pk": game.pk}),
            json.dumps(body),
            content_type="application/json",
        )
        assert response.status_code == 200, response.content
        gameday.refresh_from_db()
        return gameday.status

    # query-assertion-exempt: outcome; test_views_characterization pins the cost
    def test_a_score_moves_it(self):
        score = {"halftime_score": {"home": 6, "away": 0}}
        assert self.patch(score) == Gameday.STATUS_IN_PROGRESS

    # query-assertion-exempt: outcome; test_views_characterization pins the cost
    def test_a_request_without_a_score_does_not(self):
        assert self.patch({}) == Gameday.STATUS_DRAFT


class TestScorecardMovesTheGameday(TestCase):
    # query-assertion-exempt: a whole matchday through the API; the test above pins the cost
    def test_from_the_first_kickoff_to_the_last_final_whistle(self):
        for before in (Gameday.STATUS_PUBLISHED, Gameday.STATUS_DRAFT):
            with self.subTest(before=before):
                self.play(gameday_with(before, PLANNED, PLANNED))

    def play(self, gameday):
        first, last = gameday.gameinfo_set.order_by("pk")
        self.client.force_login(UserFactory(is_staff=True))

        def put(name, game, body=None):
            response = self.client.put(
                reverse(name, kwargs={"pk": game.pk}),
                json.dumps(body or {}),
                content_type="application/json",
            )
            assert response.status_code == 200, response.content
            gameday.refresh_from_db()
            return gameday.status

        setup = {"ctResult": "won", "direction": "left", "fhPossession": "HOME"}
        final = {"homeCaptain": "H", "awayCaptain": "A", "hasFinalScoreChanged": False}
        assert put("api-game-setup", first, setup) == Gameday.STATUS_IN_PROGRESS
        assert put("api-game-finalize", first, final) == Gameday.STATUS_IN_PROGRESS
        assert put("api-game-setup", last, setup) == Gameday.STATUS_IN_PROGRESS
        assert put("api-game-finalize", last, final) == Gameday.STATUS_COMPLETED

        # still there for everyone: only a draft is hidden
        self.client.logout()
        response = self.client.get(f"/api/gamedays/{gameday.pk}/")
        assert response.status_code == 200
        assert response.json()["status"] == Gameday.STATUS_COMPLETED


@unittest.skipIf(connection.vendor == "sqlite", "needs row locks")
class TestTwoGamesAtOnce(TransactionTestCase):
    def both(self, gameday, write):
        """``write`` both games of the gameday in transactions that overlap."""
        author = gameday.author
        started = threading.Barrier(2, timeout=10)
        errors = []

        def advance(*args, **kwargs):
            started.wait()  # everything before the status step has run in both
            advance_gameday_status(*args, **kwargs)

        def run(pk):
            try:
                write(GameService(pk), author)
            except Exception as error:  # noqa: BLE001 -- reported below
                errors.append(error)
            finally:
                connection.close()

        threads = [
            threading.Thread(target=run, args=(pk,))
            for pk in gameday.gameinfo_set.values_list("pk", flat=True)
        ]
        with patch("gamedays.service.game_service.advance_gameday_status", advance):
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(timeout=30)
        assert errors == []
        gameday.refresh_from_db()
        return gameday.status

    # query-assertion-exempt: concurrency behaviour in worker threads
    def test_two_final_whistles_complete_the_gameday(self):
        gameday = gameday_with(Gameday.STATUS_IN_PROGRESS, "2. Halbzeit", "2. Halbzeit")
        status = self.both(gameday, GameService.update_game_finished)
        assert status == Gameday.STATUS_COMPLETED

    # A push row references the gameday: written before the status step, its
    # shared lock on the gameday deadlocks the two games.
    @override_settings(LIVETICKER_PUSH_ENABLED=True)
    # query-assertion-exempt: concurrency behaviour in worker threads
    def test_two_final_whistles_with_push_messages(self):
        gameday = gameday_with(Gameday.STATUS_IN_PROGRESS, "2. Halbzeit", "2. Halbzeit")
        status = self.both(gameday, GameService.update_game_finished)
        assert status == Gameday.STATUS_COMPLETED

    @override_settings(LIVETICKER_PUSH_ENABLED=True)
    # query-assertion-exempt: concurrency behaviour in worker threads
    def test_two_kickoffs_with_push_messages(self):
        gameday = gameday_with(Gameday.STATUS_PUBLISHED, PLANNED, PLANNED)
        status = self.both(gameday, GameService.update_gamestart)
        assert status == Gameday.STATUS_IN_PROGRESS
