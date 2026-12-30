from datetime import timedelta

from django.contrib.auth.models import User
from django.urls import reverse
from django.utils import timezone
from django.test import TestCase

from notifications.models import EmailPreference, Notification
from notifications.service import invalidate_unread_count, notify

PARAMS = {"requester": "Ada", "right": "Admin", "scope": "Liga"}


class NotificationPageTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("ada", "ada@example.com", "pw")
        self.other = User.objects.create_user("bob", "bob@example.com", "pw")
        self.client.force_login(self.user)

    def add(self, user=None, **kwargs):
        return Notification.objects.create(
            user=user or self.user,
            kind="access.request_created",
            params=PARAMS,
            **kwargs,
        )

    def test_list_requires_login(self):
        self.client.logout()
        with self.assertNumQueries(0):
            response = self.client.get(reverse("notifications-list"))
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login/", response["Location"])

    def test_list_shows_only_own_newest_first_and_unread_filter(self):
        old = self.add(created_at=timezone.now() - timedelta(minutes=5))
        new = self.add(created_at=timezone.now())
        self.add(user=self.other)
        with self.assertNumQueries(5):
            response = self.client.get(reverse("notifications-list"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [n.pk for n in response.context["notifications"]], [new.pk, old.pk]
        )
        self.add(read_at=timezone.now())
        with self.assertNumQueries(5):
            response = self.client.get(reverse("notifications-list") + "?unread=1")
        self.assertEqual(
            [n.pk for n in response.context["notifications"]], [new.pk, old.pk]
        )

    def test_list_is_paginated_25_per_page(self):
        for _ in range(30):
            self.add()
        with self.assertNumQueries(5):
            response = self.client.get(reverse("notifications-list"))
        self.assertEqual(len(response.context["notifications"]), 25)
        self.assertTrue(response.context["is_paginated"])
        with self.assertNumQueries(5):
            response = self.client.get(reverse("notifications-list") + "?page=2")
        self.assertEqual(len(response.context["notifications"]), 5)

    def test_mark_all_read(self):
        self.add()
        self.add()
        invalidate_unread_count(self.user.pk)
        with self.assertNumQueries(3):
            response = self.client.post(reverse("notifications-mark-all-read"))
        self.assertRedirects(response, reverse("notifications-list"))
        self.assertFalse(
            Notification.objects.filter(user=self.user, read_at__isnull=True).exists()
        )

    def test_open_marks_read_and_redirects_internally(self):
        notification = self.add(url="/access/inbox/")
        with self.assertNumQueries(4):
            response = self.client.get(
                reverse("notifications-open", kwargs={"pk": notification.pk})
            )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], "/access/inbox/")
        notification.refresh_from_db()
        self.assertIsNotNone(notification.read_at)
        # Already-read opens redirect without a write.
        with self.assertNumQueries(3):
            response = self.client.get(
                reverse("notifications-open", kwargs={"pk": notification.pk})
            )
        self.assertEqual(response["Location"], "/access/inbox/")

    def test_open_other_users_notification_is_404(self):
        notification = self.add(user=self.other)
        with self.assertNumQueries(4):
            response = self.client.get(
                reverse("notifications-open", kwargs={"pk": notification.pk})
            )
        self.assertEqual(response.status_code, 404)

    def test_open_refuses_external_redirect(self):
        notification = self.add(url="https://evil.example/phish")
        with self.assertNumQueries(4):
            response = self.client.get(
                reverse("notifications-open", kwargs={"pk": notification.pk})
            )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], reverse("notifications-list"))

    def test_settings_shows_categories_and_stores_only_changed_choice(self):
        with self.assertNumQueries(4):
            response = self.client.get(reverse("notifications-settings"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [row["category"] for row in response.context["rows"]],
            ["access", "roster", "dbaccess", "team", "gameday"],
        )
        self.assertContains(response, "Benachrichtigungseinstellungen")
        with self.assertNumQueries(8):
            response = self.client.post(
                reverse("notifications-settings"),
                {"category": "roster", "enabled": "on"},
            )
        self.assertRedirects(response, reverse("notifications-settings"))
        self.assertEqual(
            list(EmailPreference.objects.values_list("user_id", "category", "enabled")),
            [(self.user.pk, "roster", True)],
        )

    def test_settings_rejects_an_unknown_category(self):
        with self.assertNumQueries(2):
            response = self.client.post(
                reverse("notifications-settings"), {"category": "nope"}
            )
        self.assertRedirects(response, reverse("notifications-settings"))

    def test_settings_shows_no_email_notice(self):
        self.user.email = ""
        self.user.save(update_fields=["email"])
        with self.assertNumQueries(4):
            response = self.client.get(reverse("notifications-settings"))
        self.assertContains(response, "keine E-Mail-Adresse")

    def test_list_renders_title_and_body_in_viewer_language(self):
        self.add(url="/access/inbox/")
        with self.assertNumQueries(5):
            response = self.client.get(reverse("notifications-list"))
        self.assertContains(response, "Neue Zugriffsanfrage: Ada")
        self.assertContains(response, "Ada bittet um Admin für Liga.")
        self.client.cookies["django_language"] = "en"
        with self.assertNumQueries(5):
            response = self.client.get(reverse("notifications-list"))
        self.assertContains(response, "New access request: Ada")
