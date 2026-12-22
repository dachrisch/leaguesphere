"""F5.3: the notice signal, its outbox receiver and the send-time rules."""

import datetime as dt
import json
from unittest import mock

from django.db import transaction
from django.test import TestCase, override_settings
from django.utils import timezone

from gamedays.models import Gameday, Gameinfo, GamedayNotice, TeamLog
from gamedays.service.gameday_notice import save_notice
from gamedays.signals import gameday_notice_changed
from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    GameinfoFactory,
    GameresultFactory,
    TeamFactory,
)
from liveticker.models import PushOutbox, PushSubscription, PushSubscriptionTeam
from liveticker.service import push_sender
from liveticker.service.push_outbox import enqueue_gameday_notice

P256DH = "AQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQ"
AUTH = "AgICAgICAgICAgICAgICAg"
ENDPOINT = "https://fcm.googleapis.com/subscription/notice"


class NoticePushFixture(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.gameday = GamedayFactory(
            status=Gameday.STATUS_PUBLISHED, name="Spieltag am Waldrand"
        )
        cls.home = TeamFactory(name="BBS", description="BBS")
        cls.away = TeamFactory(name="VAN", description="VAN")
        cls.game = GameinfoFactory(
            gameday=cls.gameday,
            scheduled=dt.time(15, 0),
            status=Gameinfo.STATUS_PUBLISHED,
        )
        GameresultFactory(gameinfo=cls.game, team=cls.home, isHome=True, fh=14, sh=6)
        GameresultFactory(gameinfo=cls.game, team=cls.away, isHome=False, fh=7, sh=7)

    def make_subscription(self, team=None, **prefs):
        subscription = PushSubscription.objects.create(
            endpoint=ENDPOINT, p256dh=P256DH, auth=AUTH, **prefs
        )
        PushSubscriptionTeam.objects.create(
            subscription=subscription, team=team or self.home
        )
        return subscription

    def active_notice(self, kind="cancel", message="Abgesagt wegen Sturm"):
        return GamedayNotice.objects.create(
            gameday=self.gameday, kind=kind, message=message
        )


@override_settings(LIVETICKER_PUSH_ENABLED=True)
class TestNoticeSignal(NoticePushFixture):
    def test_saving_a_notice_emits_its_content_ref(self):
        received = mock.Mock()
        gameday_notice_changed.connect(received, dispatch_uid="test.notice")
        self.addCleanup(
            gameday_notice_changed.disconnect, received, dispatch_uid="test.notice"
        )

        with self.assertNumQueries(11):
            save_notice(self.gameday, kind="cancel", message="Abgesagt", user=None)

        (call,) = [
            call
            for call in received.call_args_list
            if call.kwargs["gameday_id"] == self.gameday.pk
        ]
        notice = GamedayNotice.objects.get(gameday=self.gameday)
        assert call.kwargs["ref"] == notice.content_ref()

    def test_clearing_emits_an_empty_ref(self):
        save_notice(self.gameday, kind="info", message="Hinweis", user=None)
        received = mock.Mock()
        gameday_notice_changed.connect(received, dispatch_uid="test.notice.clear")
        self.addCleanup(
            gameday_notice_changed.disconnect,
            received,
            dispatch_uid="test.notice.clear",
        )

        with self.assertNumQueries(5):
            save_notice(self.gameday, kind="info", message="", user=None)

        assert received.call_args.kwargs["ref"] == ""


@override_settings(LIVETICKER_PUSH_ENABLED=True)
class TestNoticeReceiver(NoticePushFixture):
    def test_nothing_is_enqueued_while_push_is_disabled(self):
        with override_settings(LIVETICKER_PUSH_ENABLED=False):
            with self.assertNumQueries(9):
                save_notice(self.gameday, kind="cancel", message="Abgesagt", user=None)

        assert PushOutbox.objects.count() == 0

    def test_a_saved_notice_enqueues_one_row(self):
        with self.assertNumQueries(11):
            save_notice(self.gameday, kind="cancel", message="Abgesagt", user=None)

        row = PushOutbox.objects.get()
        notice = GamedayNotice.objects.get(gameday=self.gameday)
        assert row.kind == PushOutbox.KIND_NOTICE
        assert row.dedupe_key == f"notice:{self.gameday.pk}:{notice.content_ref()}"
        assert row.gameday == self.gameday
        assert row.notice_payload == {"kind": "cancel", "message": "Abgesagt"}

    def test_saving_the_same_notice_twice_dedupes(self):
        save_notice(self.gameday, kind="cancel", message="Abgesagt", user=None)

        with self.assertNumQueries(9):
            save_notice(self.gameday, kind="cancel", message="Abgesagt", user=None)

        assert PushOutbox.objects.count() == 1

    def test_an_edited_message_is_a_new_row(self):
        save_notice(self.gameday, kind="cancel", message="Abgesagt", user=None)

        with self.assertNumQueries(9):
            save_notice(
                self.gameday,
                kind="cancel",
                message="Abgesagt wegen Sturm",
                user=None,
            )

        assert PushOutbox.objects.count() == 2

    def test_clearing_creates_nothing_and_cancels_pending(self):
        save_notice(self.gameday, kind="cancel", message="Abgesagt", user=None)

        with self.assertNumQueries(5):
            save_notice(self.gameday, kind="cancel", message="", user=None)

        row = PushOutbox.objects.get()
        assert row.status == PushOutbox.STATUS_DEAD
        assert row.last_error == "notice cleared"

    def test_a_rolled_back_notice_leaves_no_outbox_row(self):
        with self.assertNumQueries(14):
            with transaction.atomic():
                save_notice(self.gameday, kind="cancel", message="Abgesagt", user=None)
                # Roll the caller's transaction back without an exception, so
                # the count above is still checked.
                transaction.set_rollback(True)

        assert not GamedayNotice.objects.filter(gameday=self.gameday).exists()
        assert not PushOutbox.objects.exists()

    def test_an_empty_direct_db_notice_enqueues_nothing(self):
        notice = GamedayNotice.objects.create(
            gameday=self.gameday, kind="info", message=""
        )

        with self.assertNumQueries(1):
            enqueue_gameday_notice(
                None, gameday_id=self.gameday.pk, ref=notice.content_ref()
            )

        assert PushOutbox.objects.count() == 0

    def test_a_draft_gameday_enqueues_nothing(self):
        draft = GamedayFactory(status=Gameday.STATUS_DRAFT)

        with self.assertNumQueries(10):
            save_notice(draft, kind="cancel", message="Entwurf", user=None)

        assert PushOutbox.objects.count() == 0

    def test_a_notice_cleared_between_signal_and_read_enqueues_nothing(self):
        gameday = GamedayFactory(status=Gameday.STATUS_PUBLISHED)

        with self.assertNumQueries(1):
            enqueue_gameday_notice(None, gameday_id=gameday.pk, ref="deadbeef")

        assert PushOutbox.objects.count() == 0

    def test_an_unknown_gameday_is_ignored(self):
        with self.assertNumQueries(1):
            enqueue_gameday_notice(None, gameday_id=999999, ref="deadbeef")

        assert PushOutbox.objects.count() == 0


@override_settings(
    LIVETICKER_PUSH_ENABLED=True,
    LIVETICKER_VAPID_PUBLIC_KEY="public-key",
    LIVETICKER_VAPID_PRIVATE_KEY="private-key",
)
class TestNoticeSender(NoticePushFixture):
    def setUp(self):
        patcher = mock.patch("liveticker.service.push_sender.webpush")
        self.webpush = patcher.start()
        self.addCleanup(patcher.stop)

    def make_row(self, notice, ref=None):
        return PushOutbox.objects.create(
            dedupe_key=f"notice:{self.gameday.pk}:{ref or notice.content_ref()}",
            kind=PushOutbox.KIND_NOTICE,
            gameday=self.gameday,
            ref=ref or notice.content_ref(),
            notice_payload={"kind": notice.kind, "message": notice.message},
            available_at=timezone.now() - dt.timedelta(seconds=1),
        )

    def payload(self):
        return json.loads(self.webpush.call_args.kwargs["data"])

    def test_a_notice_reaches_every_follower_regardless_of_switches(self):
        self.make_subscription(
            notify_kickoff=False, notify_touchdown=False, notify_final=False
        )
        notice = self.active_notice()
        self.make_row(notice)

        with self.assertNumQueries(9):
            push_sender.run_once()

        self.webpush.assert_called_once()

    def test_a_cancellation_names_itself(self):
        self.make_subscription()
        notice = self.active_notice(kind="cancel", message="Abgesagt")
        self.make_row(notice)

        with self.assertNumQueries(9):
            push_sender.run_once()

        assert self.payload()["title"] == "Absage · Spieltag am Waldrand"
        assert self.payload()["body"] == "Abgesagt"

    def test_an_info_notice_names_itself(self):
        self.make_subscription()
        notice = self.active_notice(kind="info", message="Feld 2 gesperrt")
        self.make_row(notice)

        with self.assertNumQueries(9):
            push_sender.run_once()

        assert self.payload()["title"] == "Hinweis · Spieltag am Waldrand"

    def test_an_empty_notice_is_not_delivered(self):
        self.make_subscription()
        notice = GamedayNotice.objects.create(
            gameday=self.gameday, kind="info", message=""
        )
        row = self.make_row(notice)

        with self.assertNumQueries(8):
            push_sender.run_once()

        self.webpush.assert_not_called()
        row.refresh_from_db()
        assert row.status == PushOutbox.STATUS_DEAD

    def test_a_changed_notice_is_not_delivered(self):
        self.make_subscription()
        notice = self.active_notice(message="Alt")
        row = self.make_row(notice)
        notice.message = "Neu"
        notice.save()

        with self.assertNumQueries(8):
            push_sender.run_once()

        self.webpush.assert_not_called()
        row.refresh_from_db()
        assert row.status == PushOutbox.STATUS_DEAD

    def test_a_cleared_notice_is_not_delivered(self):
        self.make_subscription()
        notice = self.active_notice()
        row = self.make_row(notice)
        notice.delete()

        with self.assertNumQueries(8):
            push_sender.run_once()

        self.webpush.assert_not_called()
        row.refresh_from_db()
        assert row.status == PushOutbox.STATUS_DEAD

    def test_a_gameday_returned_to_draft_is_not_delivered(self):
        self.make_subscription()
        notice = self.active_notice()
        row = self.make_row(notice)
        Gameday.objects.filter(pk=self.gameday.pk).update(status=Gameday.STATUS_DRAFT)

        with self.assertNumQueries(8):
            push_sender.run_once()

        self.webpush.assert_not_called()
        row.refresh_from_db()
        assert row.status == PushOutbox.STATUS_DEAD

    def test_a_notice_without_payload_renders_defaults(self):
        row = PushOutbox(
            kind=PushOutbox.KIND_NOTICE,
            gameday_id=self.gameday.pk,
            notice_payload=None,
        )
        row.gameday = self.gameday

        with self.assertNumQueries(0):
            payload = push_sender.payload_for(row)

        assert payload["title"] == "Hinweis · Spieltag am Waldrand"
        assert payload["body"] == ""

    def test_an_unknown_game_kind_is_not_filtered_by_a_switch(self):
        self.make_subscription(
            notify_kickoff=False, notify_touchdown=False, notify_final=False
        )
        row = PushOutbox.objects.create(
            dedupe_key="test:unknown-kind",
            kind="overtime",
            game=self.game,
            gameday=self.gameday,
        )

        with self.assertNumQueries(1):
            assert len(list(push_sender.subscriptions_for(row))) == 1

    def test_a_team_assigned_later_is_resolved_at_send_time(self):
        late = TeamFactory(name="Late")
        subscription = self.make_subscription(team=late)
        notice = self.active_notice()
        row = self.make_row(notice)

        with self.assertNumQueries(1):
            assert list(push_sender.subscriptions_for(row)) == []

        result = self.game.gameresult_set.get(isHome=True)
        result.team = late
        result.save(update_fields=["team"])

        with self.assertNumQueries(1):
            assert list(push_sender.subscriptions_for(row)) == [subscription]
