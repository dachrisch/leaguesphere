from datetime import timedelta
from io import StringIO

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone

from notifications import worker
from notifications.admin import EmailDeliveryAdmin
from notifications.models import EmailDelivery

PARAMS = {"requester": "Ada", "right": "Admin", "scope": "Liga"}


class DeliveryReportTests(TestCase):
    def setUp(self):
        self.now = timezone.now()

    def make_delivery(self, **kwargs):
        defaults = {
            "kind": "access.request_created",
            "params": PARAMS,
            "recipient_email": "ada@example.com",
            "available_at": self.now - timedelta(minutes=1),
        }
        defaults.update(kwargs)
        return EmailDelivery.objects.create(**defaults)

    def test_report_counts_statuses_and_oldest_pending_in_one_query(self):
        oldest = self.make_delivery()
        EmailDelivery.objects.filter(pk=oldest.pk).update(
            created_at=self.now - timedelta(hours=2)
        )
        self.make_delivery(
            locked_at=self.now - timedelta(seconds=worker.stale_lock_seconds() + 60)
        )
        self.make_delivery(available_at=self.now + timedelta(hours=1))
        self.make_delivery(status=EmailDelivery.FAILED)
        self.make_delivery(status=EmailDelivery.SENT)
        self.make_delivery(status=EmailDelivery.SKIPPED)
        self.make_delivery(status=EmailDelivery.RECORDED)

        with self.assertNumQueries(1):
            report = worker.delivery_report(now=self.now)

        self.assertEqual(report["pending"], 3)
        self.assertEqual(report["due"], 2)
        self.assertEqual(report["stuck"], 1)
        self.assertEqual(report["failed"], 1)
        self.assertEqual(report["sent"], 1)
        self.assertEqual(report["skipped"], 1)
        self.assertEqual(report["recorded"], 1)
        self.assertEqual(report["oldest_pending_age_seconds"], 7200)
        self.assertFalse(report["enabled"])

    @override_settings(NOTIFICATIONS_EMAIL_ENABLED=True)
    def test_empty_report_has_no_oldest_pending(self):
        with self.assertNumQueries(1):
            report = worker.delivery_report(now=self.now)

        self.assertEqual(report["pending"], 0)
        self.assertIsNone(report["oldest_pending_age_seconds"])
        self.assertTrue(report["enabled"])

    def test_command_reports_clean_state(self):
        self.make_delivery()
        out = StringIO()

        with self.assertNumQueries(1):
            call_command("notification_delivery_status", stdout=out)

        output = out.getvalue()
        self.assertIn("pending=1", output)
        self.assertIn("failed=0", output)
        self.assertIn("oldest_pending_age=", output)

    def test_command_fails_on_failed_delivery(self):
        self.make_delivery(status=EmailDelivery.FAILED)
        out = StringIO()

        with self.assertRaises(CommandError) as error:
            with self.assertNumQueries(1):
                call_command("notification_delivery_status", stdout=out)

        self.assertIn("failed=1", out.getvalue())
        self.assertIn("EmailDelivery", str(error.exception))

    def test_command_allow_failures_exits_cleanly(self):
        self.make_delivery(status=EmailDelivery.FAILED)
        out = StringIO()

        with self.assertNumQueries(1):
            call_command("notification_delivery_status", "--allow-failures", stdout=out)

        self.assertIn("failed=1", out.getvalue())


class EmailDeliveryAdminTests(SimpleTestCase):
    def test_admin_lists_failure_and_lock_columns(self):
        assert "last_error" in EmailDeliveryAdmin.list_display
        assert "locked_at" in EmailDeliveryAdmin.list_display
        assert "available_at" in EmailDeliveryAdmin.list_display
