"""Re-copy the roster domain out of passcheck's frozen tables.

The expand phase keeps passcheck's tables authoritative until the alpha
cutover, so roster's copy can go stale while we are still on the old code
paths. Run this command to bring it back in sync: it empties roster's tables
and copies the whole domain again, both inside one transaction.

It never writes to passcheck. Re-running it is safe and yields the same rows.
"""

from django.apps import apps
from django.core.management.base import BaseCommand
from django.db import transaction

from roster.legacy_copy import BATCH_SIZE, copy_roster_data, delete_roster_data


class Command(BaseCommand):
    help = "Truncate roster's tables and re-copy them from passcheck's frozen tables."

    def add_arguments(self, parser):
        parser.add_argument(
            "--batch-size",
            type=int,
            default=BATCH_SIZE,
            help="Rows read and inserted per batch (default: %(default)s).",
        )

    def handle(self, *args, **options):
        batch_size = options["batch_size"]
        with transaction.atomic():
            delete_roster_data(apps.get_model)
            counts = copy_roster_data(apps.get_model, batch_size=batch_size)
        for name, rows in counts.items():
            self.stdout.write(f"{name}: {rows}")
