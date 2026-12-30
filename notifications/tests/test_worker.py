import smtplib
from datetime import timedelta
from io import StringIO
from unittest import mock

from django.conf import settings
from django.contrib.auth.models import User
from django.core import mail
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone

from notifications import worker
from notifications.models import EmailDelivery, Notification
from notifications.service import notify

PARAMS = {"requester": "Ada", "right": "Admin", "scope": "Liga"}


class WorkerTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("ada", "ada@example.com", "pw")
        self.now = timezone.now()

    def make_delivery(self, **kwargs):
        defaults = {
            "kind": "access.request_created",
            "params": PARAMS,
            "recipient_email": "ada@example.com",
            "url": "/access/inbox/",
            "available_at": self.now - timedelta(minutes=1),
        }
        defaults.update(kwargs)
        return EmailDelivery.objects.create(**defaults)

    @override_settings(NOTIFICATIONS_EMAIL_ENABLED=False)
    def test_disabled_worker_records_pending_rows_without_sending(self):
        delivery = self.make_delivery()
        with self.assertNumQueries(4):
            stats = worker.run_once(now=self.now)
        delivery.refresh_from_db()
        self.assertEqual(delivery.status, EmailDelivery.RECORDED)
        self.assertEqual(stats.recorded, 1)
        self.assertEqual(mail.outbox, [])

    @override_settings(
        NOTIFICATIONS_EMAIL_ENABLED=True,
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    )
    def test_worker_sends_due_delivery_and_links_through_open_url(self):
        delivery = self.make_delivery(notification=self.notification())
        with self.assertNumQueries(9):
            stats = worker.run_once(limit=10, now=self.now)
        delivery.refresh_from_db()
        self.assertEqual(delivery.status, EmailDelivery.SENT)
        self.assertEqual(delivery.attempts, 1)
        self.assertEqual(stats.sent, 1)
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertEqual(message.to, ["ada@example.com"])
        self.assertEqual(message.subject, "Neue Zugriffsanfrage: Ada")
        self.assertIn(f"/notifications/{delivery.notification_id}/open/", message.body)
        self.assertIn("/notifications/settings/", message.body)
        self.assertEqual(len(message.alternatives), 1)

    def notification(self):
        return Notification.objects.create(
            user=self.user,
            kind="access.request_created",
            params=PARAMS,
            url="/access/inbox/",
        )

    @override_settings(NOTIFICATIONS_EMAIL_ENABLED=True)
    def test_transient_error_retries_with_backoff(self):
        delivery = self.make_delivery()
        fake = mock.Mock()
        fake.send.side_effect = OSError("timeout")
        with mock.patch("notifications.worker.build_email", return_value=fake):
            with self.assertNumQueries(9):
                stats = worker.run_once(now=self.now)
        delivery.refresh_from_db()
        self.assertEqual(delivery.status, EmailDelivery.PENDING)
        self.assertEqual(delivery.attempts, 1)
        self.assertGreater(delivery.available_at, self.now)
        self.assertIn("timeout", delivery.last_error)
        self.assertEqual(stats.retried, 1)

    @override_settings(NOTIFICATIONS_EMAIL_ENABLED=True)
    def test_permanent_error_fails_at_once(self):
        delivery = self.make_delivery()
        fake = mock.Mock()
        fake.send.side_effect = smtplib.SMTPDataError(550, b"rejected")
        with mock.patch("notifications.worker.build_email", return_value=fake):
            with self.assertNumQueries(9):
                stats = worker.run_once(now=self.now)
        delivery.refresh_from_db()
        self.assertEqual(delivery.status, EmailDelivery.FAILED)
        self.assertEqual(delivery.attempts, 1)
        self.assertEqual(stats.failed, 1)

    @override_settings(NOTIFICATIONS_EMAIL_ENABLED=True)
    def test_fifth_failed_attempt_marks_failed(self):
        delivery = self.make_delivery(attempts=4)
        fake = mock.Mock()
        fake.send.side_effect = OSError("timeout")
        with mock.patch("notifications.worker.build_email", return_value=fake):
            with self.assertNumQueries(9):
                worker.run_once(now=self.now)
        delivery.refresh_from_db()
        self.assertEqual(delivery.status, EmailDelivery.FAILED)
        self.assertEqual(delivery.attempts, 5)

    @override_settings(NOTIFICATIONS_EMAIL_ENABLED=True)
    def test_old_delivery_is_failed_not_sent(self):
        delivery = self.make_delivery()
        EmailDelivery.objects.filter(pk=delivery.pk).update(
            created_at=self.now - timedelta(days=4)
        )
        with self.assertNumQueries(9):
            worker.run_once(now=self.now)
        delivery.refresh_from_db()
        self.assertEqual(delivery.status, EmailDelivery.FAILED)
        self.assertIn("too old", delivery.last_error)

    def test_permanent_error_classification(self):
        with self.assertNumQueries(0):
            self.assertTrue(
                worker._is_permanent(
                    smtplib.SMTPRecipientsRefused({"x@example.com": (550, b"no")})
                )
            )
            self.assertFalse(
                worker._is_permanent(
                    smtplib.SMTPRecipientsRefused({"x@example.com": (450, b"later")})
                )
            )
            self.assertFalse(
                worker._is_permanent(smtplib.SMTPConnectError(421, b"down"))
            )
            self.assertFalse(
                worker._is_permanent(smtplib.SMTPServerDisconnected("closed"))
            )
            self.assertTrue(worker._is_permanent(ValueError("bad template")))

    @override_settings(NOTIFICATIONS_EMAIL_ENABLED=True)
    def test_run_once_counts_skipped_outcomes(self):
        with (
            mock.patch("notifications.worker.claim_due", return_value=[object()]),
            mock.patch("notifications.worker.deliver", return_value="skipped"),
            mock.patch("notifications.worker.prune", return_value=0),
            self.assertNumQueries(0),
        ):
            stats = worker.run_once(now=self.now)
        self.assertEqual(stats.skipped, 1)

    def test_run_forever_stops_after_max_batches_and_sleeps_between(self):
        sleeps = []
        with mock.patch("notifications.worker.run_once") as run_once:
            with self.assertNumQueries(0):
                worker.run_forever(max_batches=2, limit=5, sleep=sleeps.append)
        self.assertEqual(run_once.call_count, 2)
        run_once.assert_called_with(limit=5)
        self.assertEqual(sleeps, [settings.NOTIFICATIONS_EMAIL_POLL_SECONDS])

    @override_settings(NOTIFICATIONS_EMAIL_ENABLED=True)
    # query-assertion-exempt: claim mechanics are asserted by state, not a budget
    def test_abandoned_claim_is_taken_over_and_fresh_claim_is_not(self):
        abandoned = self.make_delivery(locked_at=self.now - timedelta(hours=2))
        fresh = self.make_delivery(locked_at=self.now - timedelta(seconds=10))
        claimed = worker.claim_due(10, now=self.now)
        self.assertEqual([row.pk for row in claimed], [abandoned.pk])
        fresh.refresh_from_db()
        self.assertEqual(fresh.status, EmailDelivery.PENDING)

    @override_settings(NOTIFICATIONS_EMAIL_ENABLED=True)
    # query-assertion-exempt: claim exclusivity is asserted by state, not a budget
    def test_two_workers_do_not_claim_the_same_row(self):
        self.make_delivery()
        first = worker.claim_due(10, now=self.now)
        second = worker.claim_due(10, now=self.now)
        self.assertEqual(len(first), 1)
        self.assertEqual(second, [])

    @override_settings(NOTIFICATIONS_EMAIL_ENABLED=True)
    def test_prune_removes_old_rows_only(self):
        old_read = Notification.objects.create(
            user=self.user,
            kind="access.request_created",
            params=PARAMS,
            read_at=self.now,
        )
        Notification.objects.filter(pk=old_read.pk).update(
            created_at=self.now - timedelta(days=200)
        )
        old_unread = Notification.objects.create(
            user=self.user, kind="access.request_created", params=PARAMS
        )
        Notification.objects.filter(pk=old_unread.pk).update(
            created_at=self.now - timedelta(days=400)
        )
        recent = Notification.objects.create(
            user=self.user, kind="access.request_created", params=PARAMS
        )
        old_delivery = self.make_delivery(status=EmailDelivery.SENT)
        EmailDelivery.objects.filter(pk=old_delivery.pk).update(
            created_at=self.now - timedelta(days=100)
        )
        recent_delivery = self.make_delivery(status=EmailDelivery.SENT)
        with self.assertNumQueries(7):
            pruned = worker.prune(self.now)
        self.assertTrue(pruned > 0)
        self.assertEqual(
            list(Notification.objects.values_list("pk", flat=True)), [recent.pk]
        )
        self.assertIn(
            recent_delivery.pk, EmailDelivery.objects.values_list("pk", flat=True)
        )
        self.assertNotIn(
            old_delivery.pk, EmailDelivery.objects.values_list("pk", flat=True)
        )


class CommandTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("ada", "ada@example.com", "pw")

    @override_settings(
        NOTIFICATIONS_EMAIL_ENABLED=True,
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    )
    def test_send_test_email_sends(self):
        out = StringIO()
        with self.assertNumQueries(0):
            call_command("send_test_email", "ops@example.com", stdout=out)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["ops@example.com"])

    @override_settings(NOTIFICATIONS_EMAIL_ENABLED=False)
    def test_worker_command_runs_forever_without_once(self):
        out = StringIO()
        with (
            mock.patch(
                "notifications.worker.status_snapshot", return_value={"pending": 0}
            ),
            mock.patch("notifications.worker.run_forever") as run_forever,
            self.assertNumQueries(0),
        ):
            call_command("run_notification_worker", stdout=out)
        run_forever.assert_called_once_with(max_batches=None, limit=None)
        self.assertIn("notification worker:", out.getvalue())

    @override_settings(NOTIFICATIONS_EMAIL_ENABLED=False)
    def test_worker_command_once(self):
        EmailDelivery.objects.create(
            kind="access.request_created",
            params=PARAMS,
            recipient_email="ada@example.com",
            status=EmailDelivery.PENDING,
        )
        out = StringIO()
        with self.assertNumQueries(4):
            call_command("run_notification_worker", "--once", stdout=out)
        self.assertIn("recorded=1", out.getvalue())
