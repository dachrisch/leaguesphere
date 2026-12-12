"""Close access requests that stayed open for 14 days (R4-7, D34)."""

from django.core.management.base import BaseCommand

from access.service.requests import expire


class Command(BaseCommand):
    help = "Mark open access requests older than 14 days as expired."

    def handle(self, *args, **options):
        count = expire()
        self.stdout.write(f"expired {count} access request(s)")
