from django.contrib.auth.models import AnonymousUser, User
from django.db import transaction
from django.test import TestCase, TransactionTestCase, override_settings

from notifications import catalog
from notifications.models import EmailDelivery, EmailPreference, Notification
from notifications.rendering import build_email
from notifications.service import notify, resolve, unread_count

PARAMS = {"requester": "Ada", "right": "Admin", "scope": "Liga"}


class NotifyTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            "ada", "ada@example.com", "pw", first_name="Ada"
        )

    @override_settings(NOTIFICATIONS_EMAIL_ENABLED=True)
    def test_notify_writes_in_app_and_queued_email(self):
        with self.assertNumQueries(3):
            notify(
                "access.request_created",
                users=[self.user],
                params=PARAMS,
                url="/access/inbox/",
            )
        notification = Notification.objects.get(user=self.user)
        self.assertIsNone(notification.read_at)
        delivery = EmailDelivery.objects.get(notification=notification)
        self.assertEqual(delivery.status, EmailDelivery.PENDING)
        self.assertEqual(delivery.recipient_email, "ada@example.com")

    def test_email_disabled_records_delivery(self):
        with self.assertNumQueries(3):
            notify("access.request_created", users=[self.user], params=PARAMS)
        self.assertEqual(EmailDelivery.objects.get().status, EmailDelivery.RECORDED)

    def test_kind_default_off_skips_user_email(self):
        with self.assertNumQueries(2):
            notify(
                "roster.transfer_requested",
                users=[self.user],
                params={"player": "P", "current_team": "A", "new_team": "B"},
            )
        self.assertFalse(EmailDelivery.objects.exists())

    def test_user_preference_wins_in_both_directions(self):
        EmailPreference.objects.create(
            user=self.user, category=catalog.ROSTER, enabled=True
        )
        with self.assertNumQueries(3):
            notify(
                "roster.transfer_requested",
                users=[self.user],
                params={"player": "P", "current_team": "A", "new_team": "B"},
            )
        self.assertTrue(EmailDelivery.objects.exists())

        EmailPreference.objects.create(
            user=self.user, category=catalog.ACCESS, enabled=False
        )
        with self.assertNumQueries(2):
            notify("access.request_created", users=[self.user], params=PARAMS)
        self.assertEqual(EmailDelivery.objects.count(), 1)

    def test_user_without_email_gets_in_app_only(self):
        self.user.email = ""
        self.user.save(update_fields=["email"])
        with self.assertNumQueries(2):
            notify("access.request_created", users=[self.user], params=PARAMS)
        self.assertTrue(Notification.objects.filter(user=self.user).exists())
        self.assertFalse(EmailDelivery.objects.exists())

    def test_staff_address_gets_email_without_notification(self):
        with self.assertNumQueries(1):
            notify(
                "roster.transfer_approved",
                emails=["staff@example.com", "Staff@Example.com", " "],
                params={"player": "P", "current_team": "A", "new_team": "B"},
            )
        delivery = EmailDelivery.objects.get()
        self.assertIsNone(delivery.notification_id)
        self.assertEqual(delivery.recipient_email, "staff@example.com")
        self.assertFalse(Notification.objects.exists())

    def test_actor_is_not_notified_and_duplicates_collapse(self):
        other = User.objects.create_user("bob", "bob@example.com", "pw")
        with self.assertNumQueries(3):
            notify(
                "access.request_created",
                users=[self.user, self.user, other],
                emails=["bob@example.com"],
                params=PARAMS,
                actor=self.user,
            )
        self.assertEqual(
            list(Notification.objects.values_list("user_id", flat=True)), [other.pk]
        )
        self.assertEqual(EmailDelivery.objects.count(), 1)

    # query-assertion-exempt: a catalog validation error before any query
    def test_unknown_kind_or_missing_param_is_a_programming_error(self):
        with self.assertRaises(catalog.UnknownKind):
            notify("nope", users=[self.user])
        with self.assertRaises(catalog.InvalidParams):
            notify(
                "access.request_created", users=[self.user], params={"requester": "x"}
            )

    @override_settings(NOTIFICATIONS_EMAIL_ENABLED=True)
    def test_resolve_marks_everyone_read_and_skips_pending_email(self):
        other = User.objects.create_user("bob", "bob@example.com", "pw")
        notify(
            "access.request_created",
            users=[self.user, other],
            params=PARAMS,
            subject="access_request:1",
        )
        with self.assertNumQueries(3):
            read, skipped = resolve("access_request:1")
        self.assertEqual((read, skipped), (2, 2))
        self.assertFalse(Notification.objects.filter(read_at__isnull=True).exists())
        self.assertFalse(
            EmailDelivery.objects.exclude(status=EmailDelivery.SKIPPED).exists()
        )
        # A decided notice without the subject stays unread.
        notify(
            "access.request_approved",
            users=[self.user],
            params={"right": "Admin", "scope": "Liga"},
        )
        self.assertEqual(Notification.objects.filter(read_at__isnull=True).count(), 1)

    def test_unread_count_cache_is_one_query_then_zero(self):
        with self.assertNumQueries(3):
            notify("access.request_created", users=[self.user], params=PARAMS)
        with self.assertNumQueries(1):
            self.assertEqual(unread_count(self.user), 1)
        with self.assertNumQueries(0):
            self.assertEqual(unread_count(self.user), 1)

    def test_unread_count_is_zero_for_anonymous_users(self):
        with self.assertNumQueries(0):
            self.assertEqual(unread_count(None), 0)
            self.assertEqual(unread_count(AnonymousUser()), 0)

    def test_notify_skips_missing_and_unsaved_users(self):
        with self.assertNumQueries(0):
            self.assertEqual(
                notify(
                    "access.request_created",
                    users=[None, User(username="unsaved")],
                    params=PARAMS,
                ),
                [],
            )

    def test_resolve_without_subject_is_a_no_op(self):
        with self.assertNumQueries(0):
            self.assertEqual(resolve(""), (0, 0))

    def test_build_email_without_notification_uses_the_delivery_url(self):
        delivery = EmailDelivery(
            kind="access.request_created",
            params=PARAMS,
            recipient_email="staff@example.com",
            url="/access/inbox/",
        )
        with self.assertNumQueries(0):
            message = build_email(delivery)
        self.assertIn("/access/inbox/", message.body)
        self.assertNotIn("/notifications/settings/", message.body)


class RollbackTests(TransactionTestCase):
    def test_rollback_leaves_no_rows(self):
        user = User.objects.create_user("cy", "cy@example.com", "pw")
        with self.assertRaises(RuntimeError):
            with transaction.atomic():
                with self.assertNumQueries(3):
                    notify("access.request_created", users=[user], params=PARAMS)
                raise RuntimeError("abort")
        self.assertFalse(Notification.objects.exists())
        self.assertFalse(EmailDelivery.objects.exists())
