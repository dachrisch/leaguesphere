"""F2.5: the fan push sender, its command and its cleanup."""

import datetime as dt
import itertools
import json
from io import StringIO
from unittest import mock

from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone
from pywebpush import WebPushException

from gameevents.service.vocabulary import TOUCHDOWN
from gamedays.models import Gameday, Gameinfo, TeamLog
from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    GameinfoFactory,
    GameresultFactory,
    TeamFactory,
)
from liveticker.models import PushOutbox, PushSubscription, PushSubscriptionTeam
from liveticker.service import push_sender

P256DH = "AQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQ"
AUTH = "AgICAgICAgICAgICAgICAg"
ENDPOINT = "https://fcm.googleapis.com/subscription/worker"

_KEYS = itertools.count()


def push_error(status):
    response = mock.Mock(status_code=status)
    return WebPushException("boom", response=response)


@override_settings(
    LIVETICKER_PUSH_ENABLED=True,
    LIVETICKER_VAPID_PUBLIC_KEY="public-key",
    LIVETICKER_VAPID_PRIVATE_KEY="private-key",
)
class PushWorkerFixture(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.gameday = GamedayFactory(status=Gameday.STATUS_PUBLISHED)
        cls.home = TeamFactory(name="BBS", description="BBS")
        cls.away = TeamFactory(name="VAN", description="VAN")
        cls.game = GameinfoFactory(
            gameday=cls.gameday,
            scheduled=dt.time(15, 0),
            status=Gameinfo.STATUS_PUBLISHED,
        )
        cls.home_result = GameresultFactory(
            gameinfo=cls.game, team=cls.home, isHome=True, fh=14, sh=6
        )
        GameresultFactory(gameinfo=cls.game, team=cls.away, isHome=False, fh=7, sh=7)

    def setUp(self):
        patcher = mock.patch("liveticker.service.push_sender.webpush")
        self.webpush = patcher.start()
        self.addCleanup(patcher.stop)

    def make_subscription(self, team=None, **prefs):
        subscription = PushSubscription.objects.create(
            endpoint=ENDPOINT, p256dh=P256DH, auth=AUTH, **prefs
        )
        PushSubscriptionTeam.objects.create(
            subscription=subscription, team=team or self.home
        )
        return subscription

    def make_row(self, **overrides):
        values = {
            "dedupe_key": f"test:{next(_KEYS)}",
            "kind": PushOutbox.KIND_TOUCHDOWN,
            "game": self.game,
            "gameday": self.gameday,
            "ref": "1",
            "available_at": timezone.now() - dt.timedelta(seconds=1),
        }
        values.update(overrides)
        return PushOutbox.objects.create(**values)

    def make_touchdown(self, sequence=1, is_deleted=False):
        return TeamLog.objects.create(
            gameinfo=self.game,
            team=self.home,
            sequence=sequence,
            event=TOUCHDOWN,
            half=1,
            isDeleted=is_deleted,
        )

    def payload(self):
        return json.loads(self.webpush.call_args.kwargs["data"])


class TestSender(PushWorkerFixture):
    def test_disabled_sends_nothing(self):
        row = self.make_row()

        with override_settings(LIVETICKER_PUSH_ENABLED=False):
            with self.assertNumQueries(0):
                stats = push_sender.run_once()

        self.webpush.assert_not_called()
        assert stats.claimed == 0
        row.refresh_from_db()
        assert row.status == PushOutbox.STATUS_PENDING

    def test_enabled_without_keys_fails_fast(self):
        with override_settings(LIVETICKER_VAPID_PRIVATE_KEY=""):
            with self.assertNumQueries(0):
                with self.assertRaises(ImproperlyConfigured):
                    push_sender.run_once()

    def test_a_live_touchdown_is_sent_once_and_marked(self):
        self.make_touchdown()
        self.make_subscription()
        row = self.make_row()

        with self.assertNumQueries(11):
            stats = push_sender.run_once()

        self.webpush.assert_called_once()
        info = self.webpush.call_args.kwargs["subscription_info"]
        assert info["endpoint"] == ENDPOINT
        assert info["keys"] == {"p256dh": P256DH, "auth": AUTH}
        # No redirect is ever followed and the timeout is short.
        assert self.webpush.call_args.kwargs["requests_session"].max_redirects == 0
        assert (
            self.webpush.call_args.kwargs["timeout"] == push_sender.SEND_TIMEOUT_SECONDS
        )
        assert self.payload()["title"] == "BBS 20:14 VAN"
        assert stats.sent == 1
        row.refresh_from_db()
        assert row.status == PushOutbox.STATUS_SENT

    def test_a_fan_with_the_preference_off_is_not_notified(self):
        self.make_touchdown()
        self.make_subscription(notify_touchdown=False)
        row = self.make_row()

        with self.assertNumQueries(10):
            stats = push_sender.run_once()

        self.webpush.assert_not_called()
        assert stats.skipped == 1
        row.refresh_from_db()
        assert row.status == PushOutbox.STATUS_SENT

    def test_the_score_is_rendered_at_send_time(self):
        self.make_touchdown()
        self.make_subscription()
        self.make_row()
        self.home_result.fh = 15
        self.home_result.save(update_fields=["fh"])

        with self.assertNumQueries(11):
            push_sender.run_once()

        assert self.payload()["title"] == "BBS 21:14 VAN"

    def test_an_undone_touchdown_is_skipped(self):
        self.make_touchdown(is_deleted=True)
        self.make_subscription()
        row = self.make_row()

        with self.assertNumQueries(9):
            stats = push_sender.run_once()

        self.webpush.assert_not_called()
        assert stats.skipped == 1
        row.refresh_from_db()
        assert row.status == PushOutbox.STATUS_DEAD
        assert "undone" in row.last_error

    def test_a_held_touchdown_is_retired_when_the_game_is_already_final(self):
        self.make_touchdown()
        self.make_subscription()
        row = self.make_row()
        Gameinfo.objects.filter(pk=self.game.pk).update(gameFinished=dt.time(15, 45))

        with self.assertNumQueries(9):
            stats = push_sender.run_once()

        self.webpush.assert_not_called()
        assert stats.skipped == 1
        row.refresh_from_db()
        assert row.status == PushOutbox.STATUS_DEAD
        assert "final" in row.last_error

    def test_a_held_touchdown_is_retired_when_the_game_is_completed(self):
        self.make_touchdown()
        self.make_subscription()
        row = self.make_row()
        Gameinfo.objects.filter(pk=self.game.pk).update(
            status=Gameinfo.STATUS_COMPLETED
        )

        with self.assertNumQueries(9):
            stats = push_sender.run_once()

        self.webpush.assert_not_called()
        assert stats.skipped == 1
        row.refresh_from_db()
        assert row.status == PushOutbox.STATUS_DEAD

    def test_a_stored_endpoint_outside_the_allowlist_is_not_sent(self):
        self.make_touchdown()
        subscription = self.make_subscription()
        subscription.endpoint = "https://evil.example.net/x"
        subscription.save(update_fields=["endpoint"])
        row = self.make_row()

        with self.assertNumQueries(13):
            stats = push_sender.run_once()

        self.webpush.assert_not_called()
        subscription.refresh_from_db()
        assert subscription.consecutive_failures == 1
        assert stats.removed_subscriptions == 0
        row.refresh_from_db()
        assert row.status == PushOutbox.STATUS_SENT

    def test_undo_then_redo_before_the_send_is_still_one_push(self):
        touchdown = self.make_touchdown(is_deleted=True)
        self.make_subscription()
        self.make_row()
        TeamLog.objects.filter(pk=touchdown.pk).update(isDeleted=False)

        with self.assertNumQueries(11):
            push_sender.run_once()

        self.webpush.assert_called_once()

    def test_a_row_without_a_game_is_already_final(self):
        row = self.make_row(game=None)

        with self.assertNumQueries(0):
            assert push_sender.game_is_final(row) is True

    def test_a_non_touchdown_row_skips_the_touchdown_checks(self):
        self.make_subscription()
        row = self.make_row(kind=PushOutbox.KIND_FINAL)

        with self.assertNumQueries(10):
            stats = push_sender.run_once()

        self.webpush.assert_called_once()
        assert stats.sent == 1
        row.refresh_from_db()
        assert row.status == PushOutbox.STATUS_SENT

    def test_a_notice_row_without_a_game_has_no_recipients(self):
        self.make_subscription()
        row = self.make_row(game=None, gameday=self.gameday)

        with self.assertNumQueries(0):
            assert list(push_sender.subscriptions_for(row)) == []

    def test_a_missing_side_scores_zero(self):
        with self.assertNumQueries(0):
            assert push_sender._score(None) == 0

    def test_a_team_assigned_later_is_resolved_at_send_time(self):
        late = TeamFactory(name="Late")
        subscription = self.make_subscription(team=late)
        row = self.make_row()

        with self.assertNumQueries(1):
            assert list(push_sender.subscriptions_for(row)) == []

        self.home_result.team = late
        self.home_result.save(update_fields=["team"])

        with self.assertNumQueries(1):
            assert list(push_sender.subscriptions_for(row)) == [subscription]

    def test_an_unmapped_kind_reaches_followers_without_a_switch(self):
        # F5's notice kind has no preference yet: it must not KeyError and it
        # is not filtered by a game switch.
        self.make_subscription(
            notify_kickoff=False, notify_touchdown=False, notify_final=False
        )
        row = self.make_row(kind="notice")

        with self.assertNumQueries(1):
            recipients = list(push_sender.subscriptions_for(row))

        assert len(recipients) == 1

    def test_a_permanent_rejection_is_counted(self):
        self.make_touchdown()
        subscription = self.make_subscription()
        self.make_row()
        self.webpush.side_effect = push_error(400)

        with self.assertNumQueries(13):
            stats = push_sender.run_once()

        subscription.refresh_from_db()
        assert subscription.consecutive_failures == 1
        assert stats.removed_subscriptions == 0

    def test_the_threshold_drops_a_permanently_rejected_subscription(self):
        self.make_touchdown()
        subscription = self.make_subscription()
        PushSubscription.objects.filter(pk=subscription.pk).update(
            consecutive_failures=push_sender.MAX_PERMANENT_FAILURES - 1
        )
        self.make_row()
        self.webpush.side_effect = push_error(403)

        with self.assertNumQueries(15):
            stats = push_sender.run_once()

        assert not PushSubscription.objects.filter(pk=subscription.pk).exists()
        assert stats.removed_subscriptions == 1

    def test_two_stale_copies_of_one_subscription_count_both_failures(self):
        subscription = self.make_subscription()
        stale_copy = PushSubscription.objects.get(pk=subscription.pk)

        with self.assertNumQueries(4):
            push_sender._count_permanent_failure(subscription, push_sender.BatchStats())
            push_sender._count_permanent_failure(stale_copy, push_sender.BatchStats())

        subscription.refresh_from_db()
        assert subscription.consecutive_failures == 2

    def test_a_success_resets_the_failure_counter(self):
        self.make_touchdown()
        subscription = self.make_subscription()
        PushSubscription.objects.filter(pk=subscription.pk).update(
            consecutive_failures=3
        )
        self.make_row()

        with self.assertNumQueries(12):
            push_sender.run_once()

        subscription.refresh_from_db()
        assert subscription.consecutive_failures == 0

    def test_a_transient_failure_does_not_count(self):
        self.make_touchdown()
        subscription = self.make_subscription()
        self.make_row()
        self.webpush.side_effect = push_error(503)

        with self.assertNumQueries(11):
            push_sender.run_once()

        subscription.refresh_from_db()
        assert subscription.consecutive_failures == 0

    def test_a_503_retries_with_backoff(self):
        self.make_touchdown()
        self.make_subscription()
        row = self.make_row()
        self.webpush.side_effect = push_error(503)
        before = timezone.now()

        with self.assertNumQueries(11):
            stats = push_sender.run_once()

        assert stats.retried == 1
        row.refresh_from_db()
        assert row.status == PushOutbox.STATUS_PENDING
        assert row.attempts == 1
        assert row.available_at > before
        assert row.locked_at is None

    def test_the_last_attempt_marks_the_row_dead(self):
        self.make_touchdown()
        self.make_subscription()
        row = self.make_row(attempts=4)
        self.webpush.side_effect = push_error(503)

        with self.assertNumQueries(11):
            stats = push_sender.run_once()

        assert stats.dead == 1
        row.refresh_from_db()
        assert row.status == PushOutbox.STATUS_DEAD

    def test_a_gone_subscription_is_deleted(self):
        self.make_touchdown()
        subscription = self.make_subscription()
        row = self.make_row()
        self.webpush.side_effect = push_error(410)

        with self.assertNumQueries(13):
            stats = push_sender.run_once()

        assert not PushSubscription.objects.filter(pk=subscription.pk).exists()
        assert stats.removed_subscriptions == 1
        row.refresh_from_db()
        assert row.status == PushOutbox.STATUS_SENT

    def test_a_client_error_keeps_the_subscription(self):
        self.make_touchdown()
        subscription = self.make_subscription()
        row = self.make_row()
        self.webpush.side_effect = push_error(400)

        # + 1 for the atomic failure counter of a permanent rejection.
        with self.assertNumQueries(13):
            push_sender.run_once()

        assert PushSubscription.objects.filter(pk=subscription.pk).exists()
        row.refresh_from_db()
        assert row.status == PushOutbox.STATUS_SENT

    def test_a_connection_error_retries(self):
        self.make_touchdown()
        self.make_subscription()
        row = self.make_row()
        self.webpush.side_effect = TimeoutError("timed out")

        with self.assertNumQueries(11):
            push_sender.run_once()

        row.refresh_from_db()
        assert row.attempts == 1

    def test_a_partial_failure_is_not_retried(self):
        self.make_touchdown()
        self.make_subscription()
        second = PushSubscription.objects.create(
            endpoint=ENDPOINT + "-2", p256dh=P256DH, auth=AUTH
        )
        PushSubscriptionTeam.objects.create(subscription=second, team=self.home)
        calls = {"n": 0}

        def flaky(*args, **kwargs):
            calls["n"] += 1
            if calls["n"] == 2:
                raise push_error(503)

        self.webpush.side_effect = flaky
        row = self.make_row()

        with self.assertNumQueries(11):
            push_sender.run_once()

        row.refresh_from_db()
        assert row.status == PushOutbox.STATUS_SENT
        assert row.attempts == 0

    def test_the_endpoint_and_keys_never_reach_a_log(self):
        self.make_touchdown()
        self.make_subscription()
        self.make_row()

        with self.assertLogs("liveticker", level="DEBUG") as captured:
            with self.assertNumQueries(11):
                push_sender.run_once()

        logs = "\n".join(captured.output)
        assert ENDPOINT not in logs
        assert P256DH not in logs
        assert AUTH not in logs


class TestStaleRows(PushWorkerFixture):
    """A row that waited too long is dropped, not sent as a late alert."""

    def test_a_stale_row_is_marked_dead_instead_of_sent(self):
        self.make_touchdown()
        self.make_subscription()
        row = self.make_row(available_at=timezone.now() - dt.timedelta(minutes=31))

        with self.assertNumQueries(8):
            stats = push_sender.run_once()

        self.webpush.assert_not_called()
        assert stats.dead == 1
        row.refresh_from_db()
        assert row.status == PushOutbox.STATUS_DEAD
        assert "too old" in row.last_error

    def test_a_row_inside_the_window_is_still_sent(self):
        self.make_touchdown()
        self.make_subscription()
        row = self.make_row(available_at=timezone.now() - dt.timedelta(minutes=29))

        with self.assertNumQueries(11):
            push_sender.run_once()

        self.webpush.assert_called_once()
        row.refresh_from_db()
        assert row.status == PushOutbox.STATUS_SENT

    def test_a_notice_uses_the_gameday_date_not_the_short_window(self):
        # Two hours is long dead for a match moment, but the notice still
        # belongs to today's gameday: the age guard must not retire it.
        with self.assertNumQueries(1):
            row = self.make_row(
                game=None,
                kind="notice",
                available_at=timezone.now() - dt.timedelta(hours=2),
            )

        assert not push_sender.too_old(row, timezone.now())

    def test_a_notice_after_its_gameday_is_dead(self):
        past = GamedayFactory(date=timezone.localdate() - dt.timedelta(days=2))
        row = self.make_row(
            game=None,
            kind="notice",
            gameday=past,
            available_at=timezone.now() - dt.timedelta(minutes=5),
        )

        with self.assertNumQueries(8):
            stats = push_sender.run_once()

        assert stats.dead == 1
        row.refresh_from_db()
        assert row.status == PushOutbox.STATUS_DEAD
        assert "too old" in row.last_error


class TestClaiming(PushWorkerFixture):
    def test_only_the_batch_limit_is_claimed(self):
        for _ in range(3):
            self.make_row()

        with self.assertNumQueries(5):
            rows = push_sender.claim_due(limit=2)

        assert len(rows) == 2
        assert PushOutbox.objects.filter(locked_at__isnull=True).count() == 1

    def test_a_not_yet_due_row_is_not_claimed(self):
        self.make_row(available_at=timezone.now() + dt.timedelta(hours=1))

        with self.assertNumQueries(3):
            rows = push_sender.claim_due(limit=5)

        assert rows == []

    def test_a_stale_lock_is_reclaimed_and_a_fresh_one_is_not(self):
        stale = self.make_row()
        fresh = self.make_row()
        PushOutbox.objects.filter(pk=stale.pk).update(
            locked_at=timezone.now()
            - dt.timedelta(seconds=push_sender.stale_lock_seconds() + 10)
        )
        PushOutbox.objects.filter(pk=fresh.pk).update(locked_at=timezone.now())

        with self.assertNumQueries(5):
            rows = push_sender.claim_due(limit=5)

        assert [row.pk for row in rows] == [stale.pk]

    def test_the_stale_window_covers_a_full_slow_batch(self):
        # 100 rows x (10 s timeout + margin) + margin > a 300 s fixed window,
        # so a live slow batch is never re-claimed by a second worker.
        assert push_sender.stale_lock_seconds() == 1560
        # The actual claim size wins over the setting (--limit can exceed it).
        assert push_sender.stale_lock_seconds(500) == 7560
        with self.assertNumQueries(0), override_settings(LIVETICKER_PUSH_BATCH_SIZE=1):
            assert push_sender.stale_lock_seconds() == 300

    def test_a_claim_limit_above_the_setting_extends_the_window(self):
        row = self.make_row()
        PushOutbox.objects.filter(pk=row.pk).update(
            locked_at=timezone.now() - dt.timedelta(seconds=400)
        )

        with override_settings(LIVETICKER_PUSH_BATCH_SIZE=1):
            # 400 s is past the 300 s window of a one-row claim: reclaimed.
            with self.assertNumQueries(5):
                assert [claimed.pk for claimed in push_sender.claim_due(limit=1)] == [
                    row.pk
                ]
            # The 100-row claim's window (1560 s) still protects a 400 s lock:
            # a live slow batch is not stolen.
            PushOutbox.objects.filter(pk=row.pk).update(
                locked_at=timezone.now() - dt.timedelta(seconds=400)
            )
            with self.assertNumQueries(3):
                assert push_sender.claim_due(limit=100) == []

    def test_an_empty_claim_does_not_write(self):
        with self.assertNumQueries(3):
            assert push_sender.claim_due(limit=5) == []


class TestCleanup(PushWorkerFixture):
    def test_prune_drops_old_finished_rows_only(self):
        now = timezone.now()
        old = now - dt.timedelta(days=push_sender.RETENTION_DAYS + 1)
        old_sent = self.make_row(status=PushOutbox.STATUS_SENT, sent_at=old)
        old_dead = self.make_row(status=PushOutbox.STATUS_DEAD, available_at=old)
        keep_sent = self.make_row(status=PushOutbox.STATUS_SENT, sent_at=now)
        keep_pending = self.make_row()

        with self.assertNumQueries(2):
            pruned = push_sender.prune(now)

        assert pruned == 2
        remaining = set(PushOutbox.objects.values_list("pk", flat=True))
        assert remaining == {keep_sent.pk, keep_pending.pk}
        assert old_sent.pk not in remaining
        assert old_dead.pk not in remaining

    def test_the_status_snapshot_counts_the_backlog(self):
        self.make_row()
        self.make_row(available_at=timezone.now() + dt.timedelta(hours=1))
        self.make_subscription()

        with self.assertNumQueries(4):
            snapshot = push_sender.status_snapshot()

        assert snapshot["pending"] == 2
        assert snapshot["due"] == 1
        assert snapshot["subscriptions"] == 1
        assert snapshot["oldest_due_seconds"] >= 0


class TestCommand(PushWorkerFixture):
    def test_once_processes_one_batch_and_prints_it(self):
        out = StringIO()

        with self.assertNumQueries(5):
            call_command("run_fan_push_worker", "--once", stdout=out)

        assert "claimed=0" in out.getvalue()

    def test_max_batches_bounds_the_loop(self):
        out = StringIO()

        with self.assertNumQueries(9):
            call_command("run_fan_push_worker", "--max-batches", "1", stdout=out)

        assert "fan push worker" in out.getvalue()

    def test_run_forever_repeats_until_interrupted(self):
        sleep = mock.Mock(side_effect=KeyboardInterrupt)

        with self.assertNumQueries(5):
            with self.assertRaises(KeyboardInterrupt):
                push_sender.run_forever(sleep=sleep)

        sleep.assert_called_once()

    def test_run_forever_stops_at_max_batches(self):
        sleep = mock.Mock()

        with self.assertNumQueries(10):
            push_sender.run_forever(max_batches=2, sleep=sleep)

        assert sleep.call_count == 1
