"""Stream-side guarantees: payload equality, version freshness, query budget."""

import datetime
import json

from django.core.cache import cache
from django.db import connection
from django.test import TestCase, TransactionTestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from gamedays.models import GamedayNotice
from gamedays.service.gameday_notice import save_notice
from liveticker.api.urls import API_LIVETICKER_ALL
from liveticker.stream.broadcaster import (
    Broadcaster,
    StreamQuery,
    build_payload,
    compute_world_version,
)
from liveticker.service.version import liveticker_version
from liveticker.tests.stream.fixture import make_ticker_fixture


class StreamPayloadTests(TestCase):
    def setUp(self):
        self.fixture = make_ticker_fixture()

    # query-assertion-exempt: pre-existing test; it asserts payload equality, not query cost
    def test_stream_payload_is_the_get_payload_for_the_same_query(self):
        params = {"results": "all", "gameday": str(self.fixture["gameday"].pk)}
        response = self.client.get(reverse(API_LIVETICKER_ALL), params)
        assert response.status_code == 200

        payload = build_payload(
            StreamQuery.from_params(
                results=params["results"], gameday=params["gameday"]
            )
        )

        assert json.loads(payload) == response.json()

    # query-assertion-exempt: pre-existing test; it asserts payload equality, not query cost
    def test_stream_payload_follows_the_expanded_game_parameter(self):
        game_id = self.fixture["game"].pk
        params = {"results": "all", "getAllTicksFor": str(game_id)}
        response = self.client.get(reverse(API_LIVETICKER_ALL), params)

        payload = build_payload(
            StreamQuery.from_params(results="all", ticks_for=str(game_id))
        )

        assert json.loads(payload) == response.json()


class LivetickerVersionTests(TestCase):
    def setUp(self):
        self.fixture = make_ticker_fixture()

    # query-assertion-exempt: pre-existing test; the ETag cost is pinned in test_the_version_query_count_is_pinned
    def test_etag_is_the_shared_version(self):
        gameday_id = self.fixture["gameday"].pk
        response = self.client.get(
            reverse(API_LIVETICKER_ALL), {"gameday": str(gameday_id)}
        )
        version, gameday_ids = liveticker_version(
            "gameday=" + str(gameday_id), [], [gameday_id]
        )

        assert response["ETag"] == version
        assert gameday_ids == [self.fixture["gameday"].pk]

    # query-assertion-exempt: pre-existing test; the ETag cost is pinned in test_the_version_query_count_is_pinned
    def test_a_new_tick_changes_the_version(self):
        before, _ = liveticker_version("q", [], [self.fixture["gameday"].pk])

        from gamedays.models import TeamLog

        TeamLog.objects.create(
            gameinfo=self.fixture["game"],
            team=self.fixture["home"],
            sequence=2,
            player=9,
            event="Run",
            input="",
            value=0,
            half=1,
            created_time=datetime.time(11, 30),
            author=self.fixture["author"],
        )
        after, _ = liveticker_version("q", [], [self.fixture["gameday"].pk])

        assert before != after

    # query-assertion-exempt: pre-existing test; the ETag cost is pinned in test_the_version_query_count_is_pinned
    def test_editing_a_game_changes_the_version(self):
        before, _ = liveticker_version("q", [], [self.fixture["gameday"].pk])

        game = self.fixture["game"]
        game.status = "2. Halbzeit"
        game.save(update_fields=["status", "updated_at"])
        after, _ = liveticker_version("q", [], [self.fixture["gameday"].pk])

        assert before != after


class LivetickerNoticeVersionTests(TestCase):
    """The public notice is payload, so its edits must bust the ETag.

    A cancelled gameday may see no game event at all; without the notice in
    the version, ``@condition`` would keep answering 304 and fans would never
    see the Absage.
    """

    def setUp(self):
        self.fixture = make_ticker_fixture()
        self.gameday = self.fixture["gameday"]
        self.params = {"gameday": str(self.gameday.pk)}
        cache.clear()

    def _get(self, etag=None):
        headers = {"HTTP_IF_NONE_MATCH": etag} if etag else {}
        return self.client.get(reverse(API_LIVETICKER_ALL), self.params, **headers)

    @staticmethod
    def _notice(response):
        return response.json()[0]["gameday"]["notice"]

    def test_a_conditional_get_follows_save_clear_and_kind_change(self):
        first = self._get()
        assert first.status_code == 200
        assert self._notice(first) is None

        save_notice(
            self.gameday,
            kind=GamedayNotice.KIND_INFO,
            message="Feld 2 gesperrt",
            user=self.fixture["author"],
        )
        # A stale ETag re-renders once: the notice is in the new body.
        # 16 = the version (8: the F7 name-flag lookup is 2 of them) plus the
        # rendered feed (8: one F7 config lookup and the former-name query).
        with self.assertNumQueries(16):
            after_save = self._get(first["ETag"])
        assert after_save.status_code == 200
        assert after_save["ETag"] != first["ETag"]
        assert self._notice(after_save) == {
            "kind": "info",
            "message": "Feld 2 gesperrt",
        }

        save_notice(
            self.gameday,
            kind=GamedayNotice.KIND_INFO,
            message="",
            user=self.fixture["author"],
            clear=True,
        )
        after_clear = self._get(after_save["ETag"])
        assert after_clear.status_code == 200
        assert self._notice(after_clear) is None

        save_notice(
            self.gameday,
            kind=GamedayNotice.KIND_INFO,
            message="Feld 2",
            user=self.fixture["author"],
        )
        info = self._get(after_clear["ETag"])
        save_notice(
            self.gameday,
            kind=GamedayNotice.KIND_CANCEL,
            message="Abgesagt",
            user=self.fixture["author"],
        )
        after_kind = self._get(info["ETag"])
        assert after_kind.status_code == 200
        assert self._notice(after_kind)["kind"] == "cancel"

    def test_the_version_query_count_is_pinned(self):
        # 8 = the six aggregates plus the F7 pair and config reads (only when a
        # tick exists, which this fixture has).
        with self.assertNumQueries(8):
            liveticker_version("q", [], [self.gameday.pk])


class StreamQueryBudgetTests(TransactionTestCase):
    """The poller's cost follows queries, never subscribers."""

    def setUp(self):
        self.fixture = make_ticker_fixture()

    # query-assertion-exempt: pre-existing test; it asserts that the cost does not grow with subscribers
    async def test_fifty_subscribers_cost_the_same_queries_per_tick(self):
        fixture = self.fixture
        counts = []
        builds = []

        def counting_world_version(queries):
            with CaptureQueriesContext(connection) as captured:
                value = compute_world_version(queries)
            counts.append(len(captured))
            return value

        def counting_payload(query):
            builds.append(query.key)
            return build_payload(query)

        broadcaster = Broadcaster(
            poll_seconds=60,
            world_version=counting_world_version,
            payload_builder=counting_payload,
        )
        query = StreamQuery.from_params(gameday=str(fixture["gameday"].pk))
        first = await broadcaster.subscribe(query)
        await broadcaster.tick()
        queries_for_one_subscriber = counts[-1]
        builds_for_one_subscriber = len(builds)

        others = [await broadcaster.subscribe(query) for _ in range(49)]
        await broadcaster.tick()

        assert queries_for_one_subscriber == counts[-1]
        assert len(builds) == builds_for_one_subscriber
        assert broadcaster.client_count == 50
        assert len(first.queue._queue) == 1  # its initial snapshot
        for subscription in others:
            assert len(subscription.queue._queue) == 1  # initial snapshot only
        await broadcaster.aclose()
