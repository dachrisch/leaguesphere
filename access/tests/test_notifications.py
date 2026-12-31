from datetime import timedelta

from django.test import override_settings
from django.utils import timezone

from access.models import AccessRequest
from access.service import requests as service
from access.tests.test_access_requests import RequestTestBase
from core.authz import Actor
from notifications.models import EmailDelivery, Notification


class AccessNotificationTests(RequestTestBase):
    def setUp(self):
        super().setUp()
        self.tm.email = "tm@example.org"
        self.tm.save(update_fields=["email"])

    # query-assertion-exempt: notification lifecycle rows are asserted, not a query budget
    def test_file_creates_notifications_for_approvers(self):
        row = self.file(self.target, "SCOREKEEPER", f"team:{self.w.x.pk}")
        notifications = list(
            Notification.objects.filter(subject=f"access_request:{row.pk}").order_by(
                "user__username"
            )
        )
        self.assertEqual([n.user.username for n in notifications], ["la", "tm"])
        for notification in notifications:
            self.assertEqual(notification.kind, "access.request_created")
            self.assertIsNone(notification.read_at)
            self.assertEqual(notification.url, "/access/inbox/")
            self.assertEqual(notification.actor_id, self.target.pk)
            self.assertEqual(notification.params["requester"], self.target.username)
            self.assertEqual(notification.params["right"], "Scorecard Bediener")
            self.assertIn("X", notification.params["scope"])
        delivery = EmailDelivery.objects.get(recipient_email="tm@example.org")
        self.assertEqual(delivery.kind, "access.request_created")
        self.assertEqual(delivery.status, EmailDelivery.RECORDED)

    @override_settings(NOTIFICATIONS_EMAIL_ENABLED=True)
    # query-assertion-exempt: notification lifecycle rows are asserted, not a query budget
    def test_decision_resolves_approvers_and_notifies_requester(self):
        row = self.file(self.target, "SCOREKEEPER", f"team:{self.w.x.pk}")
        decided = service.decide(self.actor(self.tm), row.pk, True, "ok")
        self.assertEqual(decided.state, AccessRequest.APPROVED)
        self.assertFalse(
            Notification.objects.filter(
                subject=f"access_request:{row.pk}", read_at__isnull=True
            ).exists()
        )
        self.assertFalse(
            EmailDelivery.objects.filter(
                subject=f"access_request:{row.pk}",
                status=EmailDelivery.PENDING,
            ).exists()
        )
        result = Notification.objects.get(
            user=self.target, kind="access.request_approved"
        )
        self.assertIsNone(result.read_at)
        self.assertEqual(result.url, "/access/my/")
        self.assertEqual(result.params["right"], "Scorecard Bediener")
        delivery = EmailDelivery.objects.get(
            recipient_email="t@example.org", kind="access.request_approved"
        )
        self.assertEqual(delivery.status, EmailDelivery.PENDING)

    # query-assertion-exempt: notification lifecycle rows are asserted, not a query budget
    def test_deny_notifies_the_requester_with_denied(self):
        row = self.file(self.target, "SCOREKEEPER", f"team:{self.w.x.pk}")
        service.decide(self.actor(self.tm), row.pk, False, "no")
        self.assertTrue(
            Notification.objects.filter(
                user=self.target, kind="access.request_denied"
            ).exists()
        )

    # query-assertion-exempt: notification lifecycle rows are asserted, not a query budget
    def test_withdraw_resolves_the_open_notification(self):
        row = self.file(self.target, "SCOREKEEPER", f"team:{self.w.x.pk}")
        service.withdraw(self.actor(self.target), row.pk)
        self.assertFalse(
            Notification.objects.filter(
                subject=f"access_request:{row.pk}", read_at__isnull=True
            ).exists()
        )

    @override_settings(NOTIFICATIONS_EMAIL_ENABLED=True)
    def test_expire_resolves_notifications_and_skips_pending_email(self):
        row = self.file(self.target, "SCOREKEEPER", f"team:{self.w.x.pk}")
        AccessRequest.objects.filter(pk=row.pk).update(
            expires_at=timezone.now() - timedelta(days=1)
        )
        with self.assertNumQueries(5):
            changed = service.expire()
        self.assertEqual(changed, 1)
        self.assertFalse(
            Notification.objects.filter(
                subject=f"access_request:{row.pk}", read_at__isnull=True
            ).exists()
        )
        self.assertFalse(
            EmailDelivery.objects.filter(
                subject=f"access_request:{row.pk}",
                status=EmailDelivery.PENDING,
            ).exists()
        )

    # query-assertion-exempt: notification lifecycle rows are asserted, not a query budget
    def test_expired_twin_is_resolved_before_a_new_request_is_filed(self):
        old = self.file(self.target, "SCOREKEEPER", f"team:{self.w.x.pk}")
        AccessRequest.objects.filter(pk=old.pk).update(
            expires_at=timezone.now() - timedelta(days=1)
        )
        new = self.file(self.target, "SCOREKEEPER", f"team:{self.w.x.pk}")
        self.assertNotEqual(old.pk, new.pk)
        self.assertFalse(
            Notification.objects.filter(
                subject=f"access_request:{old.pk}", read_at__isnull=True
            ).exists()
        )
        self.assertTrue(
            Notification.objects.filter(
                subject=f"access_request:{new.pk}", read_at__isnull=True
            ).exists()
        )

    # query-assertion-exempt: asserts recipient exclusion, not a query budget
    def test_the_requester_gets_no_own_request_notification(self):
        # The requester is excluded from approvers and from notify()'s users.
        row = self.file(self.target, "SCOREKEEPER", f"team:{self.w.x.pk}")
        assert row.is_open
        self.assertFalse(
            Notification.objects.filter(
                user=self.target, kind="access.request_created"
            ).exists()
        )
