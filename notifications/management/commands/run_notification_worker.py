"""Run the notifications email worker (separate process, like fan-push)."""

from django.core.management.base import BaseCommand

from notifications import worker


class Command(BaseCommand):
    help = "Send pending notification emails in a separate worker process."

    def add_arguments(self, parser):
        parser.add_argument(
            "--once",
            action="store_true",
            help="Process one batch and exit (tests/ops).",
        )
        parser.add_argument(
            "--limit",
            type=int,
            default=None,
            help="Rows per batch (default: NOTIFICATIONS_EMAIL_BATCH_SIZE).",
        )
        parser.add_argument(
            "--max-batches",
            type=int,
            default=None,
            help="Stop after this many batches (tests); default runs forever.",
        )

    def handle(self, *args, **options):
        if options["once"]:
            stats = worker.run_once(limit=options["limit"])
            self.stdout.write(stats.summary())
            return
        self.stdout.write(f"notification worker: {worker.status_snapshot()}")
        worker.run_forever(max_batches=options["max_batches"], limit=options["limit"])
