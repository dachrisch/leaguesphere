"""Send one test email through the configured Django email backend."""

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.core.management.base import BaseCommand
from django.utils.translation import gettext as _


class Command(BaseCommand):
    help = "Send a test email to the given address to check the email setup."

    def add_arguments(self, parser):
        parser.add_argument("address", help="Recipient address.")

    def handle(self, *args, **options):
        address = options["address"]
        subject = _("notifications.test_email.subject")
        body = _("notifications.test_email.body")
        message = EmailMultiAlternatives(
            subject=subject,
            body=body,
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=[address],
            reply_to=(
                [settings.NOTIFICATIONS_REPLY_TO]
                if getattr(settings, "NOTIFICATIONS_REPLY_TO", "")
                else None
            ),
        )
        message.send(fail_silently=False)
        self.stdout.write(self.style.SUCCESS(f"Test email sent to {address}"))
