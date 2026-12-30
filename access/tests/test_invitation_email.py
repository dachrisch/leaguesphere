from io import StringIO
from unittest import mock

from django.core import mail
from django.test import override_settings
from django.urls import reverse

from access.models import Invitation
from access.service.rollout import set_rollout
from access.tests.test_roles import RolesTestBase
from notifications.models import EmailDelivery, Notification


class InvitationEmailTests(RolesTestBase):
    def setUp(self):
        set_rollout(league=self.w.a, area="people", mode="on")

    def invite(self, **extra):
        data = {
            "invite": "1",
            "email": "new@example.org",
            "role": "LEAGUE_ADMIN",
            **extra,
        }
        self.client.force_login(self.la)
        return self.client.post(self.league_url(), data)

    @override_settings(
        NOTIFICATIONS_EMAIL_ENABLED=True,
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    )
    # query-assertion-exempt: invitation email delivery is asserted, not a query budget
    def test_invite_sends_the_link_and_shows_it_was_sent(self):
        response = self.invite()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertEqual(message.to, ["new@example.org"])
        self.assertIn("/access/invite/#", message.body)
        token = response.context["link"].split("#", 1)[1]
        self.assertIn(token, message.body)
        self.assertContains(response, "Einladungs-E-Mail an new@example.org gesendet")
        self.assertFalse(Notification.objects.exists())
        self.assertFalse(EmailDelivery.objects.exists())
        invitation = Invitation.objects.get()
        self.assertNotIn(token, invitation.token_hash)
        self.assertNotIn(token, Invitation.objects.values().get().get("token_hash", ""))

    @override_settings(NOTIFICATIONS_EMAIL_ENABLED=False)
    # query-assertion-exempt: invitation email delivery is asserted, not a query budget
    def test_disabled_email_keeps_the_page_as_before(self):
        response = self.invite()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(mail.outbox, [])
        self.assertNotContains(response, "Einladungs-E-Mail")
        invitation = Invitation.objects.get()
        self.assertIsNotNone(invitation.pk)

    @override_settings(
        NOTIFICATIONS_EMAIL_ENABLED=True,
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    )
    # query-assertion-exempt: invitation email delivery is asserted, not a query budget
    def test_failed_send_shows_copy_hint_and_logs_no_token(self):
        with mock.patch(
            "django.core.mail.EmailMultiAlternatives.send",
            side_effect=OSError("smtp down"),
        ):
            with mock.patch("access.views.roles.logger") as logger:
                response = self.invite()
                logged = " ".join(
                    str(arg)
                    for call in logger.warning.call_args_list
                    for arg in call.args
                )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "konnte nicht gesendet werden")
        token = response.context["link"].split("#", 1)[1]
        self.assertNotIn(token, logged)
        self.assertNotIn("/access/invite/#", logged)
        self.assertNotIn("smtp down", logged)
        self.assertEqual(Invitation.objects.count(), 1)
        self.assertFalse(Notification.objects.exists())
        self.assertFalse(EmailDelivery.objects.exists())
