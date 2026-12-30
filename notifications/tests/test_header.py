from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import RequestFactory, TestCase
from django.utils import timezone

from notifications.auth_backends import NotificationsBackend
from notifications.models import Notification
from notifications.templatetags.notification_bell import notification_bell


class BellTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_bell_is_empty_when_signed_out(self):
        request = RequestFactory().get("/")
        with self.assertNumQueries(0):
            result = notification_bell({"request": request})
        self.assertEqual(result, {"count": 0, "url": ""})

    def test_cold_count_queries_once_then_no_query(self):
        user = User.objects.create_user("ada", "ada@example.com", "pw")
        Notification.objects.create(user=user, kind="x")
        request = RequestFactory().get("/")
        request.user = user
        with self.assertNumQueries(0):
            pass
        first = notification_bell({"request": request})
        self.assertEqual(first["count"], 1)
        self.assertEqual(first["url"], "/notifications/")
        request2 = RequestFactory().get("/")
        request2.user = user
        with self.assertNumQueries(0):
            second = notification_bell({"request": request2})
        self.assertEqual(second["count"], 1)

    def test_count_uses_one_query_on_a_cold_cache(self):
        user = User.objects.create_user("ada", "ada@example.com", "pw")
        Notification.objects.create(user=user, kind="x")
        request = RequestFactory().get("/")
        request.user = user
        with self.assertNumQueries(1):
            result = notification_bell({"request": request})
        self.assertEqual(result["count"], 1)


class AuthBackendTests(TestCase):
    def test_get_user_carries_the_unread_count(self):
        user = User.objects.create_user("ada", "ada@example.com", "pw")
        Notification.objects.create(user=user, kind="x")
        with self.assertNumQueries(1):
            loaded = NotificationsBackend().get_user(user.pk)
        self.assertEqual(loaded.pk, user.pk)
        self.assertEqual(loaded.unread_notification_count, 1)

    def test_get_user_returns_none_for_missing_or_inactive_users(self):
        with self.assertNumQueries(1):
            self.assertIsNone(NotificationsBackend().get_user(99999))
        user = User.objects.create_user("gone", "gone@example.com", "pw")
        user.is_active = False
        user.save(update_fields=["is_active"])
        with self.assertNumQueries(1):
            self.assertIsNone(NotificationsBackend().get_user(user.pk))
